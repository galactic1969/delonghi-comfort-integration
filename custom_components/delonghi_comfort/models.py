"""Property names and command values for each supported heater model."""

from dataclasses import dataclass


@dataclass(frozen=True, kw_only=True)
class ModelProfile:
    """How one model exposes the controls shared by all heaters."""

    status_set: str
    status_on: int
    status_off: int
    setpoint_get: str
    setpoint_set: str
    eco_get: str
    eco_set: str
    lock_get: str
    lock_set: str
    # Presets, power limit, heating action and brightness.
    extended_controls: bool
    # Select entity for a power limit reported as 1..len(power_options).
    power_get: str = ""
    power_set: str = ""
    power_options: tuple[str, ...] = ()
    # Set when the setpoint may only be written while this property reads Celsius.
    temperature_unit: str | None = None


MODEL_PROFILES = {
    "DL-heater": ModelProfile(
        status_set="set_status",
        status_on=1,
        status_off=2,
        setpoint_get="temperature_setpoint",
        setpoint_set="temperature_setpoint",
        eco_get="get_eco",
        eco_set="set_eco",
        lock_get="get_lock",
        lock_set="set_lock",
        extended_controls=True,
    ),
    "DL-heaterEvo": ModelProfile(
        status_set="set_device_status",
        status_on=1,
        status_off=0,
        setpoint_get="temp_setpoint",
        setpoint_set="set_temp_setpoint",
        eco_get="eco_enable",
        eco_set="set_eco_enable",
        lock_get="key_lock",
        lock_set="set_key_lock",
        extended_controls=False,
        temperature_unit="temp_unit",
        power_get="power_level",
        power_set="set_power_level",
        power_options=("300 W", "600 W", "900 W", "1200 W", "1500 W"),
    ),
}
