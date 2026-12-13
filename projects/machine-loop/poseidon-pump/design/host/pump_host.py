"""Poseidon 3-Channel Syringe Pump Python 3 Host Library & CLI.

Uses only the Python standard library and pyserial (imported on demand for serial I/O).
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import sys
import time
from typing import Optional

# Standard BD Luer-Lok / Plastipak syringe inner diameters (mm)
SYRINGE_DIAMETERS_MM: dict[str, float] = {
    "1ml": 4.78,
    "3ml": 8.66,
    "5ml": 12.06,
    "10ml": 14.50,
    "20ml": 19.13,
    "30ml": 21.70,
    "60ml": 26.70,
}

VALID_MICROSTEPS = (1, 2, 4, 8, 16, 32)


class PumpError(RuntimeError):
    """Raised on serial communication or pump protocol errors."""


@dataclass
class ChannelStatus:
    channel: int
    state: str
    direction: str
    rate_ml_hr: float
    delivered_ml: float
    target_ml: float
    syringe_id_mm: float
    microstep: int


def resolve_syringe_diameter(syringe: str | float) -> float:
    """Resolve a syringe preset name (e.g. '1ml', '60mL', '10') or numeric ID (mm)."""
    if isinstance(syringe, (int, float)):
        val = float(syringe)
        if val <= 0.0:
            raise ValueError(f"Syringe inner diameter must be positive, got {val}")
        return val
    key = syringe.strip().lower().replace(" ", "")
    if key in SYRINGE_DIAMETERS_MM:
        return SYRINGE_DIAMETERS_MM[key]
    if f"{key}ml" in SYRINGE_DIAMETERS_MM:
        return SYRINGE_DIAMETERS_MM[f"{key}ml"]
    val = float(key)
    if val <= 0.0:
        raise ValueError(f"Syringe inner diameter must be positive, got {val}")
    return val


def to_ml_hr(rate: float, unit: str = "ml/hr") -> float:
    """Convert flow rate from 'ml/hr', 'ul/hr', or 'ml/min' to mL/hr."""
    u = unit.strip().lower()
    if u in ("ml/hr", "ml/h"):
        return rate
    if u in ("ul/hr", "ul/h", "µl/hr", "µl/h"):
        return rate / 1000.0
    if u in ("ml/min", "ml/m"):
        return rate * 60.0
    raise ValueError(f"Unsupported flow unit '{unit}'. Use ml/hr, ul/hr, or ml/min.")


def list_ports() -> list[tuple[str, str, str]]:
    """Return a list of (device, description, hwid) for available serial ports."""
    try:
        from serial.tools import list_ports as serial_list_ports  # type: ignore
    except ImportError as exc:
        raise PumpError("pyserial is required for serial port discovery (pip install pyserial).") from exc

    return [(p.device, p.description or "", p.hwid or "") for p in serial_list_ports.comports()]


class PoseidonPump:
    """Serial client for the Poseidon 3-channel syringe pump controller."""

    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 2.0, reset_wait: float = 2.0) -> None:
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.reset_wait = reset_wait
        self._ser = None

    def connect(self) -> None:
        try:
            import serial  # type: ignore
        except ImportError as exc:
            raise PumpError("pyserial is required (pip install pyserial).") from exc

        self._ser = serial.Serial(self.port, baudrate=self.baudrate, timeout=self.timeout)
        # Arduino Uno resets on DTR assertion; wait for READY banner or ping
        deadline = time.monotonic() + self.reset_wait
        while time.monotonic() < deadline:
            if self._ser.in_waiting:
                line = self._ser.readline().decode("ascii", errors="replace").strip()
                if line.startswith("READY"):
                    break
            else:
                time.sleep(0.05)
        self._ser.reset_input_buffer()
        self.ping()

    def close(self) -> None:
        if self._ser is not None:
            self._ser.close()
            self._ser = None

    def __enter__(self) -> "PoseidonPump":
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _send(self, cmd: str, multiline_ok: Optional[str] = None) -> list[str]:
        if self._ser is None or not self._ser.is_open:
            raise PumpError("Serial connection is not open.")
        self._ser.write((cmd.strip() + "\n").encode("ascii"))
        self._ser.flush()

        lines: list[str] = []
        while True:
            raw = self._ser.readline()
            if not raw:
                raise PumpError(f"Timeout waiting for reply to '{cmd}'.")
            line = raw.decode("ascii", errors="replace").strip()
            if not line:
                continue
            if line.startswith("ERR"):
                raise PumpError(f"Controller error for '{cmd}': {line}")
            if multiline_ok is not None:
                if line == multiline_ok:
                    return lines
                lines.append(line)
            else:
                if not line.startswith("OK"):
                    raise PumpError(f"Unexpected reply to '{cmd}': {line}")
                return [line]

    @staticmethod
    def _validate_channel(channel: int) -> int:
        if channel not in (0, 1, 2):
            raise ValueError(f"Channel must be 0, 1, or 2; got {channel}")
        return channel

    def ping(self) -> str:
        return self._send("PING")[0]

    def set_syringe(self, channel: int, syringe: str | float) -> str:
        ch = self._validate_channel(channel)
        id_mm = resolve_syringe_diameter(syringe)
        return self._send(f"SET_SYRINGE {ch} {id_mm:.3f}")[0]

    def set_microstep(self, channel: int, factor: int) -> str:
        ch = self._validate_channel(channel)
        if factor not in VALID_MICROSTEPS:
            raise ValueError(f"Microstep factor must be one of {VALID_MICROSTEPS}; got {factor}")
        return self._send(f"SET_MICROSTEP {ch} {factor}")[0]

    def run(self, channel: int, rate_ml_hr: float, direction: str = "INFUSE", volume_ml: float = 0.0) -> str:
        ch = self._validate_channel(channel)
        d = direction.strip().upper()
        if d not in ("INFUSE", "WITHDRAW"):
            raise ValueError(f"Direction must be INFUSE or WITHDRAW; got '{direction}'")
        if rate_ml_hr <= 0.0:
            raise ValueError(f"Flow rate must be > 0; got {rate_ml_hr}")
        if volume_ml < 0.0:
            raise ValueError(f"Volume must be >= 0; got {volume_ml}")
        return self._send(f"RUN {ch} {rate_ml_hr:.6f} {d} {volume_ml:.6f}")[0]

    def gradient(
        self,
        channel: int,
        start_ml_hr: float,
        end_ml_hr: float,
        duration_s: float,
        direction: str = "INFUSE",
        volume_ml: float = 0.0,
    ) -> str:
        ch = self._validate_channel(channel)
        d = direction.strip().upper()
        if d not in ("INFUSE", "WITHDRAW"):
            raise ValueError(f"Direction must be INFUSE or WITHDRAW; got '{direction}'")
        if start_ml_hr <= 0.0 or end_ml_hr <= 0.0 or duration_s <= 0.0 or volume_ml < 0.0:
            raise ValueError("Gradient rates and duration must be > 0, and volume >= 0.")
        return self._send(
            f"GRADIENT {ch} {start_ml_hr:.6f} {end_ml_hr:.6f} {duration_s:.3f} {d} {volume_ml:.6f}"
        )[0]

    def stop(self, channel: Optional[int] = None) -> str:
        if channel is None:
            return self._send("STOP ALL")[0]
        ch = self._validate_channel(channel)
        return self._send(f"STOP {ch}")[0]

    def enable(self, enabled: bool) -> str:
        return self._send(f"ENABLE {1 if enabled else 0}")[0]

    def status(self, channel: Optional[int] = None) -> list[ChannelStatus]:
        cmd = "STATUS" if channel is None else f"STATUS {self._validate_channel(channel)}"
        rows = self._send(cmd, multiline_ok="OK STATUS")
        result: list[ChannelStatus] = []
        for row in rows:
            parts = row.split()
            if len(parts) != 9 or parts[0] != "STATUS":
                raise PumpError(f"Malformed status line: {row}")
            result.append(
                ChannelStatus(
                    channel=int(parts[1]),
                    state=parts[2],
                    direction=parts[3],
                    rate_ml_hr=float(parts[4]),
                    delivered_ml=float(parts[5]),
                    target_ml=float(parts[6]),
                    syringe_id_mm=float(parts[7]),
                    microstep=int(parts[8]),
                )
            )
        return result


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Poseidon 3-Channel Syringe Pump Host CLI")
    parser.add_argument("-p", "--port", help="Serial port (e.g. /dev/ttyUSB0, COM3)")
    parser.add_argument("-b", "--baud", type=int, default=115200, help="Baud rate (default: 115200)")

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("ports", help="List available serial ports")

    p_syr = sub.add_parser("syringe", help="Configure syringe inner diameter and optional microstep setting")
    p_syr.add_argument("-c", "--channel", type=int, required=True, choices=[0, 1, 2])
    grp = p_syr.add_mutually_exclusive_group(required=True)
    grp.add_argument("--size", help=f"Syringe preset ({', '.join(SYRINGE_DIAMETERS_MM.keys())})")
    grp.add_argument("--diameter", type=float, help="Syringe inner diameter in mm")
    p_syr.add_argument("--microstep", type=int, choices=list(VALID_MICROSTEPS), help="Driver microstep factor")

    p_run = sub.add_parser("run", help="Start constant-flow pumping")
    p_run.add_argument("-c", "--channel", type=int, required=True, choices=[0, 1, 2])
    p_run.add_argument("-r", "--rate", type=float, required=True, help="Flow rate value")
    p_run.add_argument("--unit", default="ml/hr", choices=["ml/hr", "ul/hr", "ml/min"], help="Flow rate unit")
    p_run.add_argument("-d", "--dir", default="infuse", choices=["infuse", "withdraw"])
    p_run.add_argument("-v", "--volume", type=float, default=0.0, help="Target volume in mL (0 = continuous)")

    p_grad = sub.add_parser("gradient", help="Run a linear flow-rate gradient")
    p_grad.add_argument("-c", "--channel", type=int, required=True, choices=[0, 1, 2])
    p_grad.add_argument("--start-rate", type=float, required=True, help="Initial flow rate")
    p_grad.add_argument("--end-rate", type=float, required=True, help="Final flow rate")
    p_grad.add_argument("--duration", type=float, required=True, help="Gradient duration in seconds")
    p_grad.add_argument("--unit", default="ml/hr", choices=["ml/hr", "ul/hr", "ml/min"])
    p_grad.add_argument("-d", "--dir", default="infuse", choices=["infuse", "withdraw"])
    p_grad.add_argument("-v", "--volume", type=float, default=0.0, help="Optional max volume in mL (0 = stop at duration)")

    p_stop = sub.add_parser("stop", help="Stop one channel or all channels")
    p_stop.add_argument("-c", "--channel", default="all", help="Channel 0, 1, 2, or 'all'")

    p_en = sub.add_parser("enable", help="Enable or disable stepper motor drivers")
    p_en.add_argument("state", choices=["on", "off"])

    p_stat = sub.add_parser("status", help="Query pump channel status")
    p_stat.add_argument("-c", "--channel", type=int, choices=[0, 1, 2], help="Channel (omit for all)")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "ports":
        ports = list_ports()
        if not ports:
            print("No serial ports found.")
        else:
            for dev, desc, hwid in ports:
                print(f"{dev}\t{desc}\t{hwid}")
        return 0

    if not args.port:
        parser.error("--port is required for this command")

    with PoseidonPump(args.port, baudrate=args.baud) as pump:
        if args.command == "syringe":
            target = args.size if args.size is not None else args.diameter
            print(pump.set_syringe(args.channel, target))
            if args.microstep is not None:
                print(pump.set_microstep(args.channel, args.microstep))
        elif args.command == "run":
            rate = to_ml_hr(args.rate, args.unit)
            print(pump.run(args.channel, rate, args.dir, args.volume))
        elif args.command == "gradient":
            r0 = to_ml_hr(args.start_rate, args.unit)
            r1 = to_ml_hr(args.end_rate, args.unit)
            print(pump.gradient(args.channel, r0, r1, args.duration, args.dir, args.volume))
        elif args.command == "stop":
            ch = None if str(args.channel).lower() == "all" else int(args.channel)
            print(pump.stop(ch))
        elif args.command == "enable":
            print(pump.enable(args.state == "on"))
        elif args.command == "status":
            for st in pump.status(args.channel):
                print(
                    f"ch={st.channel} state={st.state} dir={st.direction} "
                    f"rate={st.rate_ml_hr:.4f}mL/hr vol={st.delivered_ml:.4f}/{st.target_ml:.4f}mL "
                    f"ID={st.syringe_id_mm:.3f}mm microstep=1/{st.microstep}"
                )
    return 0


if __name__ == "__main__":
    sys.exit(main())
