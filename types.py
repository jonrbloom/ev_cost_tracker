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

    def __init__(
        self, last_state: Decimal | None = None, accum_state: Decimal | None = None
    ) -> None:
        """Initialize an InputEnergyState."""
        self.last_state: Decimal | None = last_state
        self.accum_state: Decimal = accum_state


# Shared runtime_data state for a tracked energy sensor
class InputEnergySensorState(RestoreableEnergySensorState):
    """Runtime state for one input sensor."""

    def __init__(self, last_state: Decimal | None, accum_state: Decimal) -> None:
        """Initialize an InputEnergyState."""

        super().__init__(last_state=last_state, accum_state=accum_state)


@dataclass
class EVCostTrackerState:
    """Runtime state for the EV Cost Tracker."""

    # Main cost sensor
    master_id: str

    stored_energy_sensor_states: dict[str, InputEnergySensorState]

    # Values for the slaved sensors
    slaved_state: dict[str, str]

    def load_restored_sensor_states(
        self, restored_sensors: dict[str, RestoreableEnergySensorState]
    ) -> None:
        """Update restoreable sensor_state from new instance."""
        for k, v in restored_sensors.items():
            self.stored_energy_sensor_states[k].load_restore_state(v)


type EVCostTrackerConfigEntry = ConfigEntry[EVCostTrackerState]
