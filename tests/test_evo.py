"""DL-heaterEvo property mapping, using numeric telemetry from real hardware."""

import json
from pathlib import Path

import pytest
from homeassistant.components.climate import ClimateEntityFeature, HVACMode
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.delonghi_comfort import climate, select, switch
from custom_components.delonghi_comfort.const import DOMAIN
from custom_components.delonghi_comfort.coordinator import DeLonghiCoordinator
from custom_components.delonghi_comfort.models import MODEL_PROFILES

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def load(filename):
    return json.loads((FIXTURE_DIR / filename).read_text())


async def entities_for(mocker, platform, *coordinators):
    hass = mocker.MagicMock()
    entry = mocker.MagicMock()
    entry.entry_id = "entry"
    hass.data = {DOMAIN: {"entry": {"heater_coordinators": list(coordinators)}}}
    entities = []
    await platform.async_setup_entry(hass, entry, entities.extend)
    return entities


def make_coordinator(mocker, model="DL-heaterEvo"):
    coordinator = mocker.MagicMock()
    coordinator.dsn = f"{model}-dsn"
    coordinator.profile = MODEL_PROFILES[model]
    coordinator.data = {
        item["property"]["name"]: item["property"]["value"]
        for item in load("heater_evo_properties.json")
    }
    coordinator.get_device_info.return_value = {"identifiers": {(DOMAIN, model)}}
    coordinator.async_set_property = mocker.AsyncMock()
    return coordinator


async def test_reads_evo_properties(mocker):
    coordinator = make_coordinator(mocker)
    [heater] = await entities_for(mocker, climate, coordinator)
    eco, lock = await entities_for(mocker, switch, coordinator)

    assert heater.hvac_mode == HVACMode.HEAT
    assert heater.native_current_temperature == 18.2
    assert heater.native_target_temperature == 18.0
    assert heater.hvac_action is None
    assert heater.preset_mode is None
    assert heater.fan_mode is None
    assert eco.is_on
    assert not lock.is_on
    assert eco.unique_id == "delonghi_heater_DL-heaterEvo-dsn_eco"
    assert not heater.supported_features & (
        ClimateEntityFeature.FAN_MODE | ClimateEntityFeature.PRESET_MODE
    )

    coordinator.data["device_status"] = 0
    assert heater.hvac_mode == HVACMode.OFF
    for unknown in (2, None, True):
        coordinator.data["device_status"] = unknown
        assert heater.hvac_mode is None


async def test_writes_evo_properties(mocker):
    coordinator = make_coordinator(mocker)
    [heater] = await entities_for(mocker, climate, coordinator)
    eco, lock = await entities_for(mocker, switch, coordinator)
    send = coordinator.async_set_property

    for command, expected in (
        (heater.async_turn_on, ("set_device_status", 1)),
        (heater.async_turn_off, ("set_device_status", 0)),
        (eco.async_turn_off, ("set_eco_enable", 0)),
        (lock.async_turn_on, ("set_key_lock", 1)),
    ):
        await command()
        send.assert_awaited_with(*expected)
    await heater.async_set_temperature(temperature=19.5)
    send.assert_awaited_with("set_temp_setpoint", 19.5)


@pytest.mark.parametrize("unit", (1, None))
async def test_setpoint_is_refused_unless_celsius(mocker, unit):
    coordinator = make_coordinator(mocker)
    coordinator.data["temp_unit"] = unit
    [heater] = await entities_for(mocker, climate, coordinator)

    with pytest.raises(ServiceValidationError):
        await heater.async_set_temperature(temperature=20)
    coordinator.async_set_property.assert_not_awaited()


async def test_presets_and_power_are_refused(mocker):
    coordinator = make_coordinator(mocker)
    [heater] = await entities_for(mocker, climate, coordinator)

    with pytest.raises(ServiceValidationError):
        await heater.async_set_preset_mode("manual")
    with pytest.raises(ServiceValidationError):
        await heater.async_set_fan_mode("40")
    coordinator.async_set_property.assert_not_awaited()


async def test_brightness_exists_only_for_original_heater(mocker):
    original = make_coordinator(mocker, "DL-heater")
    evo = make_coordinator(mocker)

    brightness, power = await entities_for(mocker, select, original, evo)
    assert brightness.coordinator is original
    assert brightness.translation_key == "brightness"
    assert power.coordinator is evo
    assert power.translation_key == "power_level"


def test_coordinator_picks_profile_from_oem_model(mocker):
    mocker.patch(
        "homeassistant.helpers.update_coordinator.DataUpdateCoordinator.__init__",
        return_value=None,
    )
    coordinator = DeLonghiCoordinator(
        mocker.MagicMock(),
        mocker.MagicMock(),
        "dsn",
        {"oem_model": "DL-heaterEvo"},
        mocker.MagicMock(options={}),
    )
    assert coordinator.profile is MODEL_PROFILES["DL-heaterEvo"]


async def test_evo_config_entry_loads_in_home_assistant(
    hass: HomeAssistant,
    enable_custom_integrations: None,
    entity_registry: er.EntityRegistry,
    mocker,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"username": "test@example.invalid", "password": "test-password"},
    )
    entry.add_to_hass(hass)
    api = mocker.MagicMock()
    api.authenticate = mocker.AsyncMock(return_value=True)
    api.get_devices = mocker.AsyncMock(
        return_value=[{"device": {"dsn": "evo", "oem_model": "DL-heaterEvo"}}]
    )
    api.get_device_properties = mocker.AsyncMock(
        return_value=load("heater_evo_properties.json")
    )
    mocker.patch("custom_components.delonghi_comfort.DeLonghiAPI", return_value=api)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    for platform, suffix in (
        ("climate", ""),
        ("sensor", "_temperature"),
        ("switch", "_eco"),
        ("switch", "_lock"),
    ):
        entity_id = entity_registry.async_get_entity_id(
            platform, DOMAIN, f"delonghi_heater_evo{suffix}"
        )
        assert hass.states.get(entity_id) is not None
    entity_id = entity_registry.async_get_entity_id(
        "select", DOMAIN, "delonghi_heater_evo_power_level"
    )
    assert hass.states.get(entity_id).state == "900 W"
    assert len(hass.states.async_entity_ids("select")) == 1


async def test_evo_power_level_maps_one_to_five_onto_watts(mocker):
    coordinator = make_coordinator(mocker)
    [power] = await entities_for(mocker, select, coordinator)

    assert power.options == ["300 W", "600 W", "900 W", "1200 W", "1500 W"]
    for value, option in enumerate(power.options, start=1):
        coordinator.data["power_level"] = value
        assert power.current_option == option
        await power.async_select_option(option)
        coordinator.async_set_property.assert_awaited_with("set_power_level", value)
    for unknown in (0, 6, None, True):
        coordinator.data["power_level"] = unknown
        assert power.current_option is None


async def test_evo_power_level_rejects_unknown_option(mocker):
    coordinator = make_coordinator(mocker)
    [power] = await entities_for(mocker, select, coordinator)

    with pytest.raises(ServiceValidationError):
        await power.async_select_option("2000 W")
    coordinator.async_set_property.assert_not_awaited()
