"""Sensor platform for the EVCostSensor Service."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, DecimalException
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
from homeassistant.const import (
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    EntityCategory,
    UnitOfEnergy,
)
from homeassistant.core import EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.start import async_at_started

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
from .types import (
    EVCostTrackerConfigEntry,
    InputEnergySensorState,
    RestoreableEnergySensorState,
)

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class SlaveSensorEntityDescription(SensorEntityDescription):
    """EntityDescription for sensors slaved off the main sensor."""

    source_sensor: str | None = None


SLAVE_SENSORS: tuple[SlaveSensorEntityDescription, ...] = (
    SlaveSensorEntityDescription(
        key=CONF_ACCUM_IMPORT_ENERGY_SENSOR,
        name="Accum Import Energy",
        entity_category=EntityCategory.DIAGNOSTIC,
        source_sensor=CONF_IMPORT_ENERGY_SENSOR
    ),
    SlaveSensorEntityDescription(
        key=CONF_ACCUM_SOLAR_ENERGY_SENSOR,
        name="Accum Solar Energy",
        entity_category=EntityCategory.DIAGNOSTIC,
        source_sensor=CONF_SOLAR_ENERGY_SENSOR,
    ),
    SlaveSensorEntityDescription(
        key=CONF_ACCUM_EV_ENERGY_SENSOR,
        name="Accum EV Energy",
        entity_category=EntityCategory.DIAGNOSTIC,
        source_sensor=CONF_EV_ENERGY_SENSOR,
    ),
    SlaveSensorEntityDescription(
        key=CONF_NONEV_SOLAR_ENERGY_SENSOR, name="Non-EV Solar Energy"
    ),
    SlaveSensorEntityDescription(
        key=CONF_EV_SOLAR_ENERGY_SENSOR, name="EV Solar Energy"
    ),
    SlaveSensorEntityDescription(
        key=CONF_NONEV_IMPORT_ENERGY_SENSOR, name="Non-EV Import Energy"
    ),
    SlaveSensorEntityDescription(
        key=CONF_EV_IMPORT_ENERGY_SENSOR, name="EV Import Energy"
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

    # The Slaved sensors to expose the internally calculated energy components
    async_add_entities(
        [
            SlaveSensor(
                hass,
                config_entry,
                description,
                device_class=SensorDeviceClass.ENERGY,
                native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
                state_class=SensorStateClass.TOTAL,
                display_precision=3,
            )
            for description in SLAVE_SENSORS
        ]
    )


class SlaveSensor(SensorEntity):
    """Sensor measuring one component of ImportEnergy.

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
        device_class: SensorDeviceClass | None,
        state_class: SensorStateClass | None,
        native_unit_of_measurement: str | None,
        display_precision: Any | int | None
    ) -> None:
        """Initialize the slave sensor."""

        self._key = description.key
        self._attr_unique_id = f"{config_entry.unique_id}-{description.key}"
        self._attr_name = description.name
        self._source_sensor = description.source_sensor

        # A few refs to reduce typing
        self._config_entry = config_entry
        self._config_runtime_data = config_entry.runtime_data

        self._attr_entity_category = description.entity_category
        self._attr_device_class = device_class
        self._attr_state_class = state_class
        self._attr_native_unit_of_measurement = native_unit_of_measurement
        self._attr_suggested_display_precision = display_precision

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, config_entry.entry_id)},
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Run when entity is added to hass."""

        self._energy_states[self._key].slave_subscribe_update(self._async_slave_updated)

    @callback
    def _async_slave_updated(self):
        """Update the value from the stored state."""

        self._attr_available = False
        master_id = self._config_runtime_data.master_id
        if master_id is not None:
            master_state = self.hass.states.get(master_id)
            if master_state is not None:
                if master_state.state != STATE_UNAVAILABLE:
                    self._attr_available = True
                    stored_state = self._energy_states[self._key]
                    self._attr_native_value = stored_state.current_state
                    self.async_write_ha_state()

    @property
    def _energy_states(self) -> dict[str, InputEnergySensorState]:
        return self._config_runtime_data.stored_energy_sensor_states

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return any additional attributes for the sensor."""

        # Slaved sensors driven by an external input sensor reveal the
        # source entity_id and last recorded input value
        extra_attrs = {}
        stored_state = self._energy_states[self._key]
        if stored_state is not None and stored_state.source_sensor_id is not None:
            extra_attrs["source_entity_id"] = stored_state.source_sensor_id
            if stored_state.source_baseline_state is not None:
                extra_attrs["source_baseline_value"] = str(
                    stored_state.source_baseline_state
                )
            if stored_state.source_last_state is not None:
                extra_attrs["source_last_value_seen"] = str(
                    stored_state.source_last_state
                )
            if stored_state.accum_state is not None:
                extra_attrs["periodic_accum_value"] = str(stored_state.accum_state)
        return extra_attrs


@dataclass
class EVCostSensorExtraStoredData(SensorExtraStoredData):
    """Object to hold extra stored data for an AlignedEnergySensor."""

    input_energy_sensors: dict[str, RestoreableEnergySensorState]

    @override
    def as_dict(self) -> dict[str, Any]:
        """Return a dict representation of the utility sensor data."""
        data = super().as_dict()

        data["input_energy_sensors"] = {}
        for k, v in self.input_energy_sensors.items():
            state = v.to_restore_state()
            data["input_energy_sensors"][k] = state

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
        input_energy_sensors = {}
        for k, v in restored["input_energy_sensors"].items():
            input_energy_sensors[k] = RestoreableEnergySensorState.from_restore_state(v)

        return cls(
            native_value=extra.native_value,
            native_unit_of_measurement=extra.native_unit_of_measurement,
            input_energy_sensors=input_energy_sensors,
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
    _input_energy_sensor_keys: list[str] = [
        CONF_IMPORT_ENERGY_SENSOR,
        CONF_SOLAR_ENERGY_SENSOR,
        CONF_EV_ENERGY_SENSOR,
    ]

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

        # A few refs to reduce typing
        self._config_entry = config_entry
        self._config_runtime_data = config_entry.runtime_data

        # Initialise the input energy sensor state
        self._config_runtime_data.source_sensor_ids = {}
        for slave in SLAVE_SENSORS:
            # For sensors which track external input sensor we need to build
            # a dictionary to map the salve sensor to the sources entity_id
            source_id = None
            source_sensor = (
                slave.source_sensor
            )  # key identifying source sensor in config_entry
            if source_sensor is not None:
                source_id = config_entry.data[source_sensor]

            self._config_runtime_data.source_sensor_ids[slave.key] = source_id

            self._config_runtime_data.stored_energy_sensor_states[slave.key] = (
                InputEnergySensorState(source_sensor_id=source_id)
            )

        # Our entity doesn't exist yet
        self._config_runtime_data.master_id = None

        self._attr_available = False
        self._attr_native_value = Decimal(0)

        self._attr_device_class = SensorDeviceClass.ENERGY
        self._attr_state_class = SensorStateClass.TOTAL
        self._attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
        self._attr_suggested_display_precision = 3

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, config_entry.entry_id)},
            entry_type=DeviceEntryType.SERVICE,
        )

        self._cancel_collecting = None

    @property
    def _energy_states(self) -> dict[str, InputEnergySensorState]:
        return self._config_runtime_data.stored_energy_sensor_states

    @property
    def _source_sensor_ids(self) -> dict[str, str | None]:
        """Dictionary mapping slave energy sensor keys to their attached source entity_ids.

        Returns None if there is no attached source sensor.
        """
        return {
            k: v
            for k, v in self._config_runtime_data.source_sensor_ids.items()
            if v is not None
        }

    def _source_entityid_to_slavekey(self, entity_id: str) -> str | None:
        """Return the slaved sensor key tracking to input sensor with 'entity_id'.

        Returns None if the entity_id does not match one of the input energy sensors.

        """
        keys = [
            k
            for k, v in self._config_runtime_data.source_sensor_ids.items()
            if v == entity_id
        ]
        if len(keys) == 1:
            return keys[0]
        return None

    def _calc_source_current_state(self, slave_key: str) -> State | None:
        baseline = self._energy_states[slave_key].source_baseline_state
        last = self._energy_states[slave_key].source_last_state
        accum = self._energy_states[slave_key].accum_state

        return  accum + (last - baseline)

    def _load_input_energy_state(self, slave_key: str,  new_state: State | None) -> None:
        if new_state is None:
            return

        # Ignore the value until it/unless it becomes valid and known
        # If we've already computed a value, it will persist
        if new_state is None or new_state.state is None or new_state.state == STATE_UNKNOWN:
            return

        try:
            new_state_val = Decimal(new_state.state)
        except DecimalException:
            return

        # If the input sensor changes to unavailable, save that and leave
        # the stored state unchanged
        if new_state.state == STATE_UNAVAILABLE:
            # Nothing more to track if the input sensor is unavailable
            self._energy_states[slave_key].source_avail = False
            self._attr_available = False
            self.async_write_ha_state()
            return

        # Source sensor is available. Process its new state
        # Note that we need all sensors to be available to mark our
        # own sensors available
        self._energy_states[slave_key].source_avail = True

        new_state_attributes: Mapping[str, Any] = new_state.attributes or {}

        source_state_class = new_state_attributes.get(
            SensorEntityCapabilityAttribute.STATE_CLASS
        )

        baseline = self._energy_states[slave_key].source_baseline_state
        last = self._energy_states[slave_key].source_last_state
        accum = self._energy_states[slave_key].accum_state
        if self._energy_states[slave_key].source_last_state is None:
            # No previous value, so start tracking from here
            # Change is 0, and new-value becomes the initial baseline (starting point)
            baseline = new_state_val
        elif source_state_class == SensorStateClass.TOTAL_INCREASING:
            # Falling value indicates the source was reset to 0 and any new
            # value is referenced from there
            if new_state_val < last:
                # Commit calculated current interval value
                # New interval starts back at 0
                current = self._calc_source_current_state(slave_key)
                accum = current
                baseline = Decimal(0)
            # else: just continue measuring from the current baseline
        else:
            # Assumed to be TOTAL, meaning falling values are treated
            # as reducing the total energy. In this case we don't 'accumulate' at all
            # The live value is computed from baseline and last
            # baseline will have been set the first time the source goes non-None and
            # persists indefinitely
            pass

        self._energy_states[slave_key].source_last_state = new_state_val
        self._energy_states[slave_key].accum_state = accum
        self._energy_states[slave_key].source_baseline_state = baseline

        # Calculate new current_state from updated values
        self._energy_states[slave_key].current_state = self._calc_source_current_state(slave_key)

        self._update_value()

    @callback
    def async_input_changed(self, event: EventStateChangedData) -> None:
        """Called when an input sensors state changes."""

        entity_id = event.data["entity_id"]
        slave_key = self._source_entityid_to_slavekey(entity_id)
        if slave_key is None:
            _LOGGER.warning(
                "%s received an state change event from unknown sensor %s",
                self.name,
                entity_id,
            )
            return

        new_state = event.data["new_state"]
        self._load_input_energy_state(slave_key, new_state)

    @callback
    def async_subscribe_to_input_events(self, event) -> None:
        """Subscribe to Input Sensor Events."""

        collectees = self._source_sensor_ids.values()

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

    # Initialize the source trackers directly from the external sensor states
    # This accelerates the startup of the sensor by not waiting for the first
    # change to occur on each sensor
    def _init_source_state(self) -> None:
        """Initialize tracked source energy states directly from the external sensors.

        This accelerates the startup of the sensor by not waiting for the first
        change to occur on each sensor.
        """
        for sensor_id in self._source_sensor_ids.values():
            source_state = self.hass.states.get(sensor_id)

            slave_key = self._source_entityid_to_slavekey(sensor_id)
            self._load_input_energy_state(slave_key, source_state)

    def _all_inputs_avail(self) -> bool:
        """Return sensor availability from input sensor states."""

        for sensor_id in self._source_sensor_ids.values():
            slave_key = self._source_entityid_to_slavekey(sensor_id)
            if not self._energy_states[slave_key].source_avail:
                return False
        return True

    def _update_value(self) -> None:
        """Recalculate the cost from the latest input data."""

        if not self._all_inputs_avail():
            return

        self._attr_available = True

        import_total = self._energy_states[CONF_ACCUM_IMPORT_ENERGY_SENSOR].current_state
        ev_total = self._energy_states[CONF_ACCUM_EV_ENERGY_SENSOR].current_state
        solar_total = self._energy_states[CONF_ACCUM_SOLAR_ENERGY_SENSOR].current_state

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

        self._energy_states[CONF_NONEV_SOLAR_ENERGY_SENSOR].current_state = nonev_solar
        self._energy_states[CONF_EV_SOLAR_ENERGY_SENSOR].current_state = ev_solar
        self._energy_states[CONF_NONEV_IMPORT_ENERGY_SENSOR].current_state = nonev_import
        self._energy_states[CONF_EV_IMPORT_ENERGY_SENSOR].current_state = ev_import

        self.async_write_ha_state()

        for slave in SLAVE_SENSORS:
            self._energy_states[slave.key].notify_update()


    async def async_added_to_hass(self) -> None:
        """Run when entity is added to hass."""

        # Our entity exists now
        self._config_runtime_data.master_id = self.entity_id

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

            self._config_runtime_data.load_restored_sensor_states(
                last_sensor_data.input_energy_sensors
            )

        # Load any input sensor state that is already available
        self._init_source_state()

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
            self._config_runtime_data.restorable_energy_states,
        )

    @override
    async def async_get_last_sensor_data(
        self,
    ) -> EVCostSensorExtraStoredData | None:
        """Restore Extra Stored Data."""
        if (restored_last_extra_data := await self.async_get_last_extra_data()) is None:
            return None

        return EVCostSensorExtraStoredData.from_dict(restored_last_extra_data.as_dict())
