"""A drive base adapted to an owned controller keeps both H-bridge channels."""
from hardware_splicer import inventory_topology as it
from hardware_splicer.pcb.module_registry import find_module
from hardware_splicer.plan_to_graph import load_catalog_data


def _driver_inputs(mcu: str) -> dict[str, str]:
    recipe = load_catalog_data()["recipes"]["robot_drive_base"]
    adapted, _ = it.adapt_recipe_to_inventory(recipe, {"module_overrides": {"mcu": mcu}})
    return {
        w["to"]["pin"]: w["from"]["pin"]
        for w in adapted["wires"]
        if w["from"]["role"] == "mcu" and w["to"]["role"] == "drv" and w["to"]["pin"].startswith("IN")
    }


def test_an_esp32_devkit_drive_base_drives_both_motor_channels() -> None:
    # GPIO15 and GPIO4 carry channel A, so the two fixed fallback names leave one free pin.
    inputs = _driver_inputs("esp32-devkit")
    assert set(inputs) == {"IN1", "IN2", "IN3", "IN4"}
    assert len(set(inputs.values())) == 4
    pins = {p["id"]: p["role"] for p in find_module("esp32-devkit")["pins"]}
    for channel_b in (inputs["IN3"], inputs["IN4"]):
        assert pins[channel_b] in {"digital_io", "pwm", "digital_out"}
        assert channel_b not in it._ESP32_STRAPPING_PINS


def test_a_strapping_pin_is_used_for_the_second_channel_only_when_nothing_else_is_free(monkeypatch) -> None:
    real = it.find_module

    def only_strapping_left(module_id):
        spec = real(module_id)
        if module_id != "esp32-devkit":
            return spec
        keep = {"VIN", "3V3", "GND", "GPIO2", "GPIO4", "GPIO5", "GPIO15"}
        return {**spec, "pins": [p for p in spec["pins"] if p["id"] in keep]}

    monkeypatch.setattr(it, "find_module", only_strapping_left)
    inputs = _driver_inputs("esp32-devkit")
    assert {inputs["IN3"], inputs["IN4"]} == {"GPIO2", "GPIO5"}


def test_the_stock_drive_base_is_left_as_the_catalogue_wrote_it() -> None:
    recipe = load_catalog_data()["recipes"]["robot_drive_base"]
    adapted, _ = it.adapt_recipe_to_inventory(recipe, {})
    assert adapted["wires"] == recipe["wires"]
