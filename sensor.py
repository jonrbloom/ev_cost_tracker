"""Sensor platform for the EVCostSensor Service."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import (
    Decimal,
    DecimalException,
    InvalidOperation as DecimalInvalidOperation,
)
import logging
from typing import Any, Self, override

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityCapabilityAttribute,
    SensorEntityDescription,
    SensorExtraStoredData,
    SensorStateClass,
)
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, UnitOfEnergy
from homeassistant.core import EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import StateType

from .const import (
    CONF_ACCUM_EV_ENERGY_SENSOR,
    CONF_ACCUM_IMPORT_ENERGY_SENSOR,
    CONF_ACCUM_SOLAR_ENERGY_SENSOR,
    CONF_EV_CHARGE_COST_SENSOR,
    CONF_EV_ENERGY_SENSOR,
    CONF_EV_IMPORT_ENERGY_SENSOR,
    CONF_EV_SOLAR_ENERGY_SENSOR,
    CONF_IMPORT_ENERGY_SENSOR,
    CONF_NONEV_IMPORT_ENERGY_SENSOR,
    CONF_NONEV_SOLAR_ENERGY_SENSOR,
    CONF_SOLAR_ENERGY_SENSOR,
    DOMAIN,
)
from .types import EVCostTrackerConfigEntry

_LOGGER = logging.getLogger(__name__)


@dataclass(kw_only=True, frozen=True)
class SlaveSensorEntityDescription(SensorEntityDescription):
    """Describes a Sensor that is slaved to the main EVCostSensor.

    The derived sensors get their data from the main sensor.
    """

    input_sensor: str


SLAVE_SENSORS: tuple[SlaveSensorEntityDescription, ...] = (
    SlaveSensorEntityDescription(
        key=CONF_ACCUM_IMPORT_ENERGY_SENSOR,
        name="Accum Import Energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        input_sensor="",
    ),
    SlaveSensorEntityDescription(
        key=CONF_ACCUM_SOLAR_ENERGY_SENSOR,
        name="Accum Solar Energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        input_sensor="",
    ),
    SlaveSensorEntityDescription(
        key=CONF_ACCUM_EV_ENERGY_SENSOR,
        name="Accum EV Energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        input_sensor="",
    ),
    SlaveSensorEntityDescription(
        key=CONF_NONEV_SOLAR_ENERGY_SENSOR,
        name="Non-EV Solar Energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        input_sensor="",
    ),
    SlaveSensorEntityDescription(
        key=CONF_EV_SOLAR_ENERGY_SENSOR,
        name="EV Solar Energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        input_sensor="",
    ),
    SlaveSensorEntityDescription(
        key=CONF_NONEV_IMPORT_ENERGY_SENSOR,
        name="Non-EV Import Energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        input_sensor="",
    ),
    SlaveSensorEntityDescription(
        key=CONF_EV_IMPORT_ENERGY_SENSOR,
        name="EV Import Energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL,
        input_sensor="",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: EVCostTrackerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the individual sensors."""

    async_add_entities(
        # The main EVCostSensor
        # This exposes the total EV Cost, and also pushes the breakdown costs
        # and intermediate values to the individual child sensors
        [EVCostSensor(hass, config_entry, CONF_EV_CHARGE_COST_SENSOR, "EV Charge Cost")]
    )

    # The Slaved sensors
    async_add_entities(
        # The main EVCostSensor
        # This exposes the total EV Cost, and also pushes the breakdown costs
        # and intermediate values to the individual child sensors
        [SlaveSensor(hass, config_entry, description) for description in SLAVE_SENSORS]
    )


class SlaveSensor(SensorEntity):
    """Sensor measuring non-ev component of ImportEnergy.

    Aligned Energy Sensors record the accumulated energy for a sensor
    starting from the first time its config_entry is loaded. All such
    sensors will therefore be aligned in time, and can be combined
    arithmetically.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: EVCostTrackerConfigEntry,
        description: SlaveSensorEntityDescription,
    ) -> None:
        """Initialize the slave sensor."""

        self._key = description.key
        self._attr_unique_id = f"{config_entry.unique_id}-{description.key}"
        self._attr_name = description.name

        self._config_entry = config_entry

        self._attr_device_class = description.device_class
        self._attr_state_class = description.state_class
        self._attr_native_unit_of_measurement = description.native_unit_of_measurement
        self._attr_suggested_display_precision = 2

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, config_entry.entry_id)},
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    @override
    def native_value(self) -> float | int | Decimal:
        """Return the value from the main sensor."""

        return self._config_entry.runtime_data.slaved_state[self._key]

    @property
    @override
    def available(self) -> bool:
        """Return the availability from the main sensor."""
        master_id = self._config_entry.runtime_data.master_id
        if master_id is not None:
            master_state = self.hass.states.get(master_id)
            return master_state.state != STATE_UNAVAILABLE

        # Master not added yet
        return False


@dataclass
class EVCostSensorExtraStoredData(SensorExtraStoredData):
    """Object to hold extra stored data for an AlignedEnergySensor."""

    # Last detected energy values from the input sensors
    last_input_raw_states: dict[str, Decimal | None]

    # Accumulated energy values from the input sensors
    last_input_accum_states: dict[str, Decimal | None]

    @classmethod
    def state_as_dictentry(cls, state: StateType | Decimal | dict[str, Any]) -> Any:
        """Return a dict representation of the sensor data."""
        if isinstance(state, str | int | float | None):  # StateType
            result = state
        elif isinstance(state, Decimal):
            result = {
                "__type": str(type(state)),
                "decimal_str": str(state),
            }
        elif isinstance(state, dict):
            # State is a dictionary, keyed by str
            # Create a nested dict result, recursively
            result = {}
            for k, v in state.items():
                result[k] = cls.state_as_dictentry(v)
        else:
            raise TypeError(
                "{DOMAIN.state_as_dict()}: Unsupported input type {type(state)}"
            )

        return result

    @classmethod
    def state_from_dict(
        cls, value: str | dict[str, Any]
    ) -> StateType | Decimal | dict[str, Any]:
        """Return the state from a dict representation."""
        try:
            result = value
            if isinstance(value, dict):
                if "__type" in value:
                    type_ = value["__type"]
                    if type_ == "<class 'decimal.Decimal'>":
                        result = Decimal(value["decimal_str"])
                    else:
                        raise ValueError(
                            "{DOMAIN.state_from_dict()}: Unsupported value type {type_}"
                        )
                else:
                    result = {}
                    for k, v in value.items():
                        result[k] = cls.state_from_dict(v)
        except TypeError:
            # value is not a dict
            pass
        except KeyError:
            # value is a dict, but does not have all values
            return None
        except DecimalInvalidOperation:
            # value couldn't be returned from decimal_str
            return None

        return result

    @classmethod
    def state_from_restored(
        cls, restored: dict[str, Any], key: str
    ) -> StateType | Decimal | dict[str, Any]:
        """Return the state from selected element of restored data."""
        try:
            return cls.state_from_dict(restored[key])
        except KeyError, TypeError:
            # restored is not a dict, or does not have our values
            return None

    @override
    def as_dict(self) -> dict[str, Any]:
        """Return a dict representation of the utility sensor data."""
        data = super().as_dict()

        data["last_input_raw_states"] = self.state_as_dictentry(
            self.last_input_raw_states
        )
        data["last_input_accum_states"] = self.state_as_dictentry(
            self.last_input_accum_states
        )

        return data

    @classmethod
    @override
    def from_dict(cls, restored: dict[str, Any]) -> Self | None:
        """Initialize a stored sensor state from a dict."""

        # Get the native_value and native_unit_of_measurement
        extra = SensorExtraStoredData.from_dict(restored)
        if extra is None:
            return None

        # Get our extra state
        last_input_raw_states = cls.state_from_restored(
            restored, "last_input_raw_states"
        )
        last_input_accum_states = cls.state_from_restored(
            restored, "last_input_accum_states"
        )

        return cls(
            native_value=extra.native_value,
            native_unit_of_measurement=extra.native_unit_of_measurement,
            last_input_raw_states=last_input_raw_states,
            last_input_accum_states=last_input_accum_states,
        )


class EVCostSensor(RestoreSensor):
    """Sensor measuring non-ev component of ImportEnergy.

    Aligned Energy Sensors record the accumulated energy for a sensor
    starting from the first time its config_entry is loaded. All such
    sensors will therefore be aligned in time, and can be combined
    arithmetically.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: EVCostTrackerConfigEntry,
        id: str,
        name: str,
    ) -> None:
        """Initialize the sensor."""

        self._attr_unique_id = f"{config_entry.unique_id}-{id}"
        self._attr_name = name

        self._config_entry = config_entry

        # Initialise all of the energy input sensor state
        self._input_sensor_ids = {}
        self._input_last_raw_states = {}
        self._input_accum_states = {}
        for key in [
            CONF_IMPORT_ENERGY_SENSOR,
            CONF_SOLAR_ENERGY_SENSOR,
            CONF_EV_ENERGY_SENSOR,
        ]:
            self._input_sensor_ids[key] = self._config_entry.data[key]
            self._input_last_raw_states[key] = None
            self._input_accum_states[key] = 0

        # Our entity doesn't exist yet
        self._config_entry.runtime_data.master_id = None

        # Initialize the slaved state values
        for slave in SLAVE_SENSORS:
            self._config_entry.runtime_data.slaved_state[slave.key] = Decimal(0)

        self._attr_available = False
        self._attr_native_value = 0

        self._attr_device_class = SensorDeviceClass.ENERGY
        self._attr_state_class = SensorStateClass.TOTAL
        self._attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
        self._attr_suggested_display_precision = 2

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, config_entry.entry_id)},
            entry_type=DeviceEntryType.SERVICE,
        )

        self._cancel_collecting = None

    @staticmethod
    def _validate_state(state: State | None) -> Decimal | None:
        """Parse the state as a Decimal if available."""
        try:
            return Decimal(state.state)
        except DecimalException:
            return None

    def _input_entity_id_to_key(self, entity_id: str) -> str | None:
        keys = [k for k, v in self._input_sensor_ids.items() if v == entity_id]
        if len(keys) == 1:
            return keys[0]
        return None

    @callback
    def async_input_changed(self, event: EventStateChangedData) -> None:
        """Called when an input sensors state changes."""

        entity_id = event.data["entity_id"]
        entity_key = self._input_entity_id_to_key(entity_id)
        if entity_key is None:
            _LOGGER.warning(
                "%s received an state change event from unknown sensor %s",
                self.name,
                entity_id,
            )
            return

        new_state = event.data["new_state"]

        if new_state is None:
            return

        new_state_attributes: Mapping[str, Any] = new_state.attributes or {}

        source_state_class = new_state_attributes.get(
            SensorEntityCapabilityAttribute.STATE_CLASS
        )

        new_state_val = self._validate_state(new_state)
        if (new_state_val is None) or (new_state.state == STATE_UNKNOWN):
            # Ignore the value until it/unless it becomes valid
            # If we've already computed a value, it will persist
            return

        change = 0
        if new_state.state != STATE_UNAVAILABLE:
            if self._input_last_raw_states[entity_key] is None:
                # No previous value. Change is 0, and new-value becomes the
                # starting point
                change = 0
            elif source_state_class == SensorStateClass.TOTAL_INCREASING:
                # Falling value indicates the source was reset to 0 and any new
                # value is referenced from there
                change = new_state_val
            else:
                # Assumed to be TOTAL, meaning falling values are treated
                # as reducing the total energy
                change = new_state_val - self._input_last_raw_states[entity_key]

        self._input_last_raw_states[entity_key] = new_state_val
        self._input_accum_states[entity_key] += change

        self._update_value(write_state=True)

    @callback
    def async_subscribe_to_input_events(self, event) -> None:
        """Subscribe to Input Sensor Events."""

        collectees = self._input_sensor_ids.values()

        _LOGGER.debug(
            "<%s> collecting %s from input sensors <%s>",
            self.name,
            self.native_unit_of_measurement,
            collectees,
        )

        self._cancel_collecting = async_track_state_change_event(
            self.hass, collectees, self.async_input_changed
        )

        _LOGGER.debug("<%s> event subscription successful", self.name)

    def _all_inputs_avail(self) -> bool:
        """Return sensor availability from input sensor states."""

        for key, entity_id in self._input_sensor_ids.items():
            source_state = self.hass.states.get(entity_id)
            if source_state is None or source_state.state == STATE_UNAVAILABLE:
                return False

            # Initialise any undefined raw input states from the source sensor
            if self._input_last_raw_states[key] is None:
                self._input_last_raw_states[key] = self._validate_state(source_state)

                # If still None, treat like unavailable
                # We never store a change from valid state to None, so this
                # only occurs while we are waiting for the input state to
                # become valid for the first time
                if self._input_last_raw_states[key] is None:
                    return False
        return True

    def _update_value(self, write_state: bool = False) -> None:
        """Recalculate the cost from the latest input data."""

        # Update internal calculations only when all inputs are available
        if self._all_inputs_avail():
            self._attr_available = True

            slaved_state = self._config_entry.runtime_data.slaved_state

            import_total = self._input_accum_states[CONF_IMPORT_ENERGY_SENSOR]
            ev_total = self._input_accum_states[CONF_EV_ENERGY_SENSOR]
            solar_total = self._input_accum_states[CONF_SOLAR_ENERGY_SENSOR]

            # import_total is the total energy consumed from the Grid
            # ev_total is the total energy consumption for EV charging
            # solar_total is the total energy being provided by Solar

            # We assume that all the EV charging energy comes from the grid first
            # any remaining EV energy is attributed to solar
            ev_solar = max(0, ev_total - import_total)

            # Therefore the non-solar component of ev_total must be imported
            ev_import = max(0, ev_total - ev_solar)

            # Any solar left over from charging is non-ev energy
            nonev_solar = max(0, solar_total - ev_solar)

            # Finally, any imported energy left over from charging is non-ev
            nonev_import = max(0, import_total - ev_import)

            self._attr_native_value = nonev_import + (nonev_solar * 0)

            slaved_state[CONF_ACCUM_IMPORT_ENERGY_SENSOR] = import_total
            slaved_state[CONF_ACCUM_SOLAR_ENERGY_SENSOR] = solar_total
            slaved_state[CONF_ACCUM_EV_ENERGY_SENSOR] = ev_total

            slaved_state[CONF_NONEV_SOLAR_ENERGY_SENSOR] = nonev_solar
            slaved_state[CONF_EV_SOLAR_ENERGY_SENSOR] = ev_solar
            slaved_state[CONF_NONEV_IMPORT_ENERGY_SENSOR] = nonev_import
            slaved_state[CONF_EV_IMPORT_ENERGY_SENSOR] = ev_import
        else:
            self._attr_available = False

        if write_state:
            self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        """Run when entity is added to hass."""

        # Our entity exists now
        self._config_entry.runtime_data.master_id = self.entity_id

        # We need to subscribe to input sensors changes only once HA has started
        self.async_on_remove(
            async_at_started(self.hass, self.async_subscribe_to_input_events)
        )

        if (last_sensor_data := await self.async_get_last_sensor_data()) is not None:
            # The previous state is loaded, but we remain UNAVAILABLE until
            # all input sensors become available
            self._attr_native_value = last_sensor_data.native_value
            self._attr_native_unit_of_measurement = (
                last_sensor_data.native_unit_of_measurement
            )
            self._input_last_raw_states = last_sensor_data.last_input_raw_states
            self._input_accum_states = last_sensor_data.last_input_accum_states

            self._update_value(write_state=False)

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Run when entity will be removed from hass."""
        if self._cancel_collecting:
            self._cancel_collecting()
            self._cancel_collecting = None

    @callback
    def _handle_update(self, value: float) -> None:
        """Store the new value and write it."""
        self._attr_native_value = value
        self.async_write_ha_state()

    @property
    @override
    def extra_restore_state_data(self) -> EVCostSensorExtraStoredData:
        """Return sensor specific state data to be restored."""
        return EVCostSensorExtraStoredData(
            self.native_value,
            self.native_unit_of_measurement,
            self._input_last_raw_states,
            self._input_accum_states,
        )

    @override
    async def async_get_last_sensor_data(
        self,
    ) -> EVCostSensorExtraStoredData | None:
        """Restore Extra Stored Data."""
        if (restored_last_extra_data := await self.async_get_last_extra_data()) is None:
            return None

        return EVCostSensorExtraStoredData.from_dict(restored_last_extra_data.as_dict())
