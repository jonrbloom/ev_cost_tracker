"""The EV Cost Tracker integration."""

import logging

import probatio

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_EV_ENERGY_SENSOR,
    CONF_IMPORT_ENERGY_SENSOR,
    CONF_SOLAR_ENERGY_SENSOR,
    DOMAIN,
)
from .types import EVCostTrackerConfigEntry, EVCostTrackerState

_PLATFORMS: list[Platform] = [Platform.SENSOR]

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, config_entry: EVCostTrackerConfigEntry
) -> None:
    """Set up EV Cost Tracker from a config entry."""

    entity_registry = er.async_get(hass)

    config_entry.runtime_data = EVCostTrackerState(None, {}, {})

    import_sensor: str = config_entry.data[CONF_IMPORT_ENERGY_SENSOR]
    solar_gen_sensor: str = config_entry.data[CONF_SOLAR_ENERGY_SENSOR]
    ev_charge_energy_sensor: str = config_entry.data[CONF_EV_ENERGY_SENSOR]

    for e in [import_sensor, solar_gen_sensor, ev_charge_energy_sensor]:
        try:
            er.async_validate_entity_id(entity_registry, e)
        except probatio.Invalid:
            # The entity is identified by an unknown entity registry ID
            _LOGGER.error(
                "Failed to setup %s for unknown entity %s",
                DOMAIN,
                e,
            )

    await hass.config_entries.async_forward_entry_setups(config_entry, _PLATFORMS)


async def async_unload_entry(
    hass: HomeAssistant, entry: EVCostTrackerConfigEntry
) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, _PLATFORMS)
