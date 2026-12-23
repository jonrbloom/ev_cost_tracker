"""Runtime state for the EV Cost Tracker integration."""

from collections.abc import Callable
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
    def __energy_from_dictentry(
        restored: dict[str, Any] | None,
        key: str,
        init_to_zero: bool = False
    ) -> Decimal | None:
        """Return a Decimal energy value from a dict representation.

        Args:
            restored:       Dictionary containing keyed state
            key:            Key to required dict entry
            init_to_zero:   True to init missing entries to Decimal(0)
                            False to init missing entries to None
        """
        try:
            value = restored[key]
        except KeyError:
            return Decimal(0) if init_to_zero else None

        result = value
        try:
            if value is None:
                return None

            type_ = value["__type"]
            if type_ == "<class 'decimal.Decimal'>":
                result = Decimal(value["decimal_str"])
            else:
                raise ValueError(
                    "{DOMAIN._energy_from_dict()}: Unsupported value type {type_}"
                )
        except TypeError, KeyError, DecimalInvalidOperation:
            # value couldn't be converted
            return None

        return result

    @classmethod
    def __build_energy_state(cls,
                             state: dict[str, Any],
                             key: str,
                             value: Decimal | None
    ) -> None:
        """Insert a non-None energy state into the dictionary.

        If the value is None, it is not inserted
        """
        save_state = cls.__energy_as_dictentry(value)
        if save_state is not None:
            state[key] = save_state

    def to_restore_state(self) -> dict[str, Any]:
        """Return a dict representation of the restoreable state.

        State that is None is not inserted
        """

        state: dict[str, Any] = {}
        self.__build_energy_state(state, "source_last_state", self.source_last_state)
        self.__build_energy_state(state, "accum_state", self.accum_state)
        self.__build_energy_state(
            state, "source_baseline_state", self.source_baseline_state
        )

        return state

    @classmethod
    def from_restore_state(cls, restored: dict[str, Any]) -> Self:
        """Initialise new instance from a restored dictionary."""

        new = cls()
        new.source_baseline_state = cls.__energy_from_dictentry(
            restored, "last_baseline_state", init_to_zero=True
        )

        new.source_last_state = cls.__energy_from_dictentry(
            restored, "source_last_state"
        )
        new.accum_state = cls.__energy_from_dictentry(
            restored, "accum_state", init_to_zero=True)

        return new

    __slots__ = ['_is_restoreable', 'accum_state', 'source_baseline_state', 'source_last_state']

    def load_restore_state(self, restore_sensor: RestoreableEnergySensorState) -> None:
        """Load state from a restored instance.

        Note that state is restored even if is_restoreable is False.
        """
        self.accum_state = restore_sensor.accum_state
        self.source_baseline_state = restore_sensor.source_baseline_state
        self.source_last_state = restore_sensor.source_last_state

    @property
    def is_restoreable(self) -> bool:
        """Indicates whether this instance should be placed in restored state."""
        return self._is_restoreable

    def __init__(
        self,
        restoreable: bool = True,
        source_last_state: Decimal | None = None,
        accum_state: Decimal | None = None,
        source_baseline_state: Decimal | None = None,
    ) -> None:
        """Initialize an InputEnergyState."""

        # Not all potentially restoreable instances are actually saved
        self._is_restoreable = restoreable

        # The last value seen from the input sensor
        self.source_last_state: Decimal | None = source_last_state

        # The committed, accumulated values from all previous periods
        self.accum_state: Decimal | None = accum_state

        # The starting value for the current measurement period
        self.source_baseline_state: Decimal | None = source_baseline_state


# Shared runtime_data state for a tracked energy sensor
class InputEnergySensorState(RestoreableEnergySensorState):
    """Runtime state for one input sensor."""

    __slots__ = [
        '_source_sensor_id',
        '_update_subscribers',
        'current_state',
        'source_avail'
    ]

    def __init__(
        self,
        source_sensor_id: str | None,
        source_last_state: Decimal | None = None,
        accum_state: Decimal = Decimal(0),
        source_baseline_state: Decimal | None = None,
        current_state: Decimal | None = None,
    ) -> None:
        """Initialize an InputEnergyState."""

        # 'Potentially' Restoreable state first
        # Only sensors backed by an input sensor are acvtually restorable
        restoreable: bool = source_sensor_id is not None
        super().__init__(
            restoreable,
            source_last_state=source_last_state,
            accum_state=accum_state,
            source_baseline_state=source_baseline_state,
        )

        # Non-restoreable state
        self._source_sensor_id = source_sensor_id
        self.current_state = current_state
        self.source_avail = False
        self._update_subscribers: list[Callable[[], Any]] = []

    @property
    def source_sensor_id(self) -> str | None:
        """Read-only: entity_id of the associated input sensor, if any.

        None if this is not a tied to an input sensor.
        """
        return self._source_sensor_id

    def slave_subscribe_update(self,
                               action: Callable[[], None]):
        """Register callback to receive update notifications."""
        self._update_subscribers.append(action)

    def notify_update(self):
        """Call all registered notify callbacks."""
        for cb in self._update_subscribers:
            cb()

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
