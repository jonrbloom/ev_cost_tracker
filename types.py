"""Runtime state for the EV Cost Tracker integration."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation as DecimalInvalidOperation
from typing import Self

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.typing import Any


class RestoreableEnergySensorState:
    """Base class for storing only the restoreable InputEnergySensorState."""

    @staticmethod
    def __energy_as_dictentry(energy: Decimal | None) -> dict[str, str] | None:
        """Return a dict representation of an energy value."""
        if energy is None:
            result = None
        elif isinstance(energy, Decimal):
            result = {
                "__type": str(type(energy)),
                "decimal_str": str(energy),
            }
        else:
            raise TypeError(
                "{DOMAIN.__energy_as_dictentry()}: Unsupported input type {type(energy)}"
            )

        return result

    @staticmethod
    def __energy_from_dictentry(value: dict[str, Any] | None) -> Decimal | None:
        """Return an energy value from a dict representation."""
        result = value
        try:
            if value is None:
                return None

            type_ = value["__type"]
            if type_ == "<class 'decimal.Decimal'>":
                result = Decimal(value["decimal_str"])
            else:
                raise ValueError(
                    "{DOMAIN.state_from_dict()}: Unsupported value type {type_}"
                )
        except TypeError, KeyError, DecimalInvalidOperation:
            # value couldn't be converted
            return None

        return result

    def to_restore_state(self) -> dict[str, str]:
        """Return a dict representation of the restoreable state."""

        return {
            "last_state": self.__energy_as_dictentry(self.last_state),
            "accum_state": self.__energy_as_dictentry(self.accum_state),
        }

    @classmethod
    def from_restore_state(cls, restored: dict[str, Any]) -> Self:
        """Initialise new instance from a restored dictionary."""

        new = cls()
        new.last_state = cls.__energy_from_dictentry(restored["last_state"])
        new.accum_state = cls.__energy_from_dictentry(restored["accum_state"])

        return new

    def load_restore_state(self, restore_sensor: RestoreableEnergySensorState) -> None:
        """Load state from a restored instance."""
        self.last_state = restore_sensor.__dict__.update(restore_sensor.__dict__)

    @property
    def is_restoreable(self) -> bool:
        """Indicates whether this instance should be placed in restored state."""
        return self._is_restoreable

    def __init__(
        self,
        restoreable: bool = True,
        last_state: Decimal | None = None,
        accum_state: Decimal | None = None,
    ) -> None:
        """Initialize an InputEnergyState."""

        self._is_restoreable = restoreable
        self.last_state: Decimal | None = last_state
        self.accum_state: Decimal = accum_state


# Shared runtime_data state for a tracked energy sensor
class InputEnergySensorState(RestoreableEnergySensorState):
    """Runtime state for one input sensor."""

    def __init__(
        self,
        last_state: Decimal | None,
        accum_state: Decimal,
        source_sensor_id: str | None,
    ) -> None:
        """Initialize an InputEnergyState."""

        # 'Potentially' Restoreable state first
        # Only sensors backed by an input sensor are acvtually restorable
        restoreable: bool = source_sensor_id is not None
        super().__init__(restoreable, last_state=last_state, accum_state=accum_state)

        # Non-restoreable state
        self._source_sensor_id = source_sensor_id

    @property
    def source_sensor_id(self) -> str | None:
        """Returns the entity_id of the associated input sensor, if any.

        Return None if this is not a tied to n input sensor.
        """
        return self._source_sensor_id


@dataclass
class EVCostTrackerState:
    """Runtime state for the EV Cost Tracker."""

    # Main cost sensor
    master_id: str

    # Dictionary mapping slave sensor keys to their input sensors entity_id's
    # None if there is no corresponding source sensor
    source_sensor_ids: dict[str, str | None]
    stored_energy_sensor_states: dict[str, InputEnergySensorState]

    def __init__(self) -> None:
        """Construct our shared state instance."""
        self.master_id = None
        self.source_sensor_ids = {}
        self.stored_energy_sensor_states = {}

    def load_restored_sensor_states(
        self, restored_sensors: dict[str, RestoreableEnergySensorState]
    ) -> None:
        """Update restoreable sensor_state from new instance."""
        for k, v in restored_sensors.items():
            if v.is_restoreable:
                self.stored_energy_sensor_states[k].load_restore_state(v)

    @property
    def restorable_energy_states(self) -> dict[str, InputEnergySensorState]:
        """The subset of stored_energy_sensor_states that is restoeable."""

        restoreable_states: dict[str, InputEnergySensorState] = {
            k: v
            for k, v in self.stored_energy_sensor_states.items()
            if v.is_restoreable
        }
        return restoreable_states


type EVCostTrackerConfigEntry = ConfigEntry[EVCostTrackerState]
