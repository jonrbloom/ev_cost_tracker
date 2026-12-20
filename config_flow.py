"""Config flow for the EV Cost Tracker integration."""

import logging
from typing import Any, override

import probatio

from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN, SensorDeviceClass
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector

# from homeassistant.helpers.schema_config_entry_flow import (
#    SchemaCommonFlowHandler,
#    SchemaConfigFlowHandler,
#    SchemaFlowError,
#    SchemaFlowFormStep,
# )
from .const import (
    CONF_EV_ENERGY_SENSOR,
    CONF_IMPORT_ENERGY_SENSOR,
    CONF_SOLAR_ENERGY_SENSOR,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_NAME): selector.TextSelector(),
        probatio.Required(CONF_IMPORT_ENERGY_SENSOR): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain=SENSOR_DOMAIN, device_class=SensorDeviceClass.ENERGY
            )
        ),
        probatio.Required(CONF_SOLAR_ENERGY_SENSOR): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain=SENSOR_DOMAIN, device_class=SensorDeviceClass.ENERGY
            )
        ),
        probatio.Required(CONF_EV_ENERGY_SENSOR): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain=SENSOR_DOMAIN, device_class=SensorDeviceClass.ENERGY
            )
        ),
    }
)


async def validate_input(
    hass: HomeAssistant, user_input: dict[str, Any]
) -> dict[str, Any]:
    """Validate the user input.

    user_input has the keys from STEP_USER_DATA_SCHEMA with values provided by the user.
    """

    # If your PyPI package is not built with async, pass your methods
    # to the executor:
    # await hass.async_add_executor_job(
    #     your_validate_func, data[CONF_USERNAME], data[CONF_PASSWORD]
    # )

    # Return info that you want to store in the config entry.
    return user_input


class ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for EV Cost Tracker."""

    VERSION = 1

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                info = await validate_input(self.hass, user_input)

                await self.async_set_unique_id(info[CONF_NAME])
                self._abort_if_unique_id_configured()
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                return self.async_create_entry(title=info[CONF_NAME], data=user_input)

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )
