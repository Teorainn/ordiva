"""A small, observable Credit-harvesting world for the template Runtime."""

from .runtime import (
    COLONY_TEMPLATE_ID,
    BASE_COORD,
    RESOURCE_POSITIONS,
    RESOURCE_STOCKS,
    STATE_LABELS,
    ColonyRuntime,
    SimulationError,
    create_colony,
    load_colony,
)
from .template import colony_template, colony_template_dict

__all__ = [
    "BASE_COORD",
    "COLONY_TEMPLATE_ID",
    "ColonyRuntime",
    "RESOURCE_POSITIONS",
    "RESOURCE_STOCKS",
    "STATE_LABELS",
    "SimulationError",
    "colony_template",
    "colony_template_dict",
    "create_colony",
    "load_colony",
]
