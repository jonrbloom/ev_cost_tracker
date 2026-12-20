"""Runtime state for the EV Cost Tracker integration."""

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry


@dataclass
class EVCostTrackerState:
    """Runtime state for the EV Cost Tracker."""

    # Main cost sensor
    master_id: str

    # Values for the slaved sensors
    slaved_state: dict[str, str]


type EVCostTrackerConfigEntry = ConfigEntry[EVCostTrackerState]
