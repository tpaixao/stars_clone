"""Production queue models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

ITEM_TYPES = (
    "mine",
    "factory",
    "defense",
    "ship",
    "stargate",
    "starbase",
    "mass_driver",
    "terraform_gravity",
    "terraform_temperature",
    "terraform_radiation",
)

# Terraform item -> the environment axis it moves (toward the owner's ideal)
TERRAFORM_ITEM_AXES = {
    "terraform_gravity": "gravity",
    "terraform_temperature": "temperature",
    "terraform_radiation": "radiation",
}


@dataclass
class ProductionItem:
    """One entry in a planet's production queue."""

    item_type: str  # "mine" | "factory" | "defense" | "ship"
    quantity: int = 1
    design_id: Optional[int] = None  # required when item_type == "ship"
    # Resources invested in the unit currently being built
    progress: int = 0
    # Whether the current unit's mineral cost has been deducted from the surface
    minerals_paid: bool = False
