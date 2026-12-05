# Test vector for the rover's decision logic, run by hardware_splicer.integrations.qemu_esp32 on an emulated ESP32-C3
# (MicroPython) and on the host Python. Each result is one "@@HS|" line; the script ends with the END line.
import rover_logic as r

cfg = {"motor_v_max": 4.8, "cutoff_v": 6.4, "deadman_ms": 600, "phone_stream_url": ""}
n = 0


def emit(*parts):
    global n
    print("@@HS|%d|%r" % (n, parts))
    n += 1


for b in (None, 0, 5.0, 6.39, 6.4, 7.4, 8.4, 12.6):
    emit("max_duty", b, repr(r.max_duty(4.8, b)))
for s in (-1.2, -0.5, 0, 0.37, 0.6, 1, 0.1234567):
    for lim in (1.0, 0.649, 0.5714285714285714):
        emit("bridge", s, lim, repr(r.bridge(s, lim)))
for uv in (0, 1234567, 2100000, 3300000, 1587301):
    emit("volts", uv, repr(r.battery_volts(uv, 4.03)))
ro = r.Rover(cfg)
emit("drive", repr(ro.handle("/drive?l=0.6&r=-0.4&ms=400", 1000)))
emit("tick while the command runs", repr(ro.tick(1200, 7.4)))
emit("tick after the dead-man time", repr(ro.tick(1500, 7.4)))
emit("tick on a low battery", repr(ro.tick(1500, 6.39)))
emit("status", ro.handle("/status", 61000)[2])
emit("bad query", repr(ro.handle("/drive?l=abc", 2000)))
emit("drive on a low battery", repr(ro.handle("/drive?l=0.5&r=0.5", 2000)))
emit("unknown route", repr(ro.handle("/nope", 2000)))
emit("page length", len(ro.handle("/", 0)[2]))
print("@@HS|END")
