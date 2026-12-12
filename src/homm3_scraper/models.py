"""Data classes representing a scraped artifact and its effects."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Effect:
    type: str
    attack: int = 0
    defense: int = 0
    power: int = 0
    knowledge: int = 0
    description: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Effect:
        return cls(
            type=data.get("type", ""),
            attack=data.get("attack", 0),
            defense=data.get("defense", 0),
            power=data.get("power", 0),
            knowledge=data.get("knowledge", 0),
            description=data.get("description", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"type": self.type}
        if self.attack:
            result["attack"] = self.attack
        if self.defense:
            result["defense"] = self.defense
        if self.power:
            result["power"] = self.power
        if self.knowledge:
            result["knowledge"] = self.knowledge
        if self.description:
            result["description"] = self.description
        return result


@dataclass
class Artifact:
    name: str
    expansion_id: str
    slot: str
    artifact_class: str
    cost: int | None
    effect: list[Effect] = field(default_factory=list)
    combo: str = ""
    url: str = ""
    image_file: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Artifact:
        return cls(
            name=data["name"],
            expansion_id=data.get("expansionId", ""),
            slot=data.get("slot", ""),
            artifact_class=data.get("class", ""),
            cost=data.get("cost"),
            effect=[Effect.from_dict(e) for e in data.get("effect", [])],
            combo=data.get("combo", ""),
            url=data.get("url", ""),
            image_file=data.get("imageFile", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "expansionId": self.expansion_id,
            "slot": self.slot,
            "class": self.artifact_class,
            "cost": self.cost,
            "effect": [e.to_dict() for e in self.effect],
            "combo": self.combo,
            "url": self.url,
            "imageFile": self.image_file,
        }
