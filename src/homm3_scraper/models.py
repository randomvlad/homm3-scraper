"""Data classes representing scraped artifacts, external dwellings, adventure map objects,
creatures, secondary skills, spells, war machines and heroes."""

import re
from dataclasses import dataclass, field, fields
from typing import Any

# Environments of adventure map objects.
LAND, WATER, SUBTERRANEAN = "Land", "Water", "Subterranean"


def json_key(name: str) -> str:
    """Convert a field name to its JSON key, e.g. "image_file" -> "imageFile"."""
    return re.sub(r"_([a-z])", lambda match: match[1].upper(), name)


def to_json(value: Any) -> Any:
    if isinstance(value, Model):
        return value.to_dict()
    if isinstance(value, list):
        return [to_json(item) for item in value]
    return value


class Model:
    """Base of the data classes. Their fields are in the order of the JSON."""

    def to_dict(self) -> dict[str, Any]:
        """Convert to JSON: each field by its name in camel case, or by the "json" key in
        its metadata, for names that are Python keywords or too vague."""
        return {
            f.metadata.get("json", json_key(f.name)): to_json(getattr(self, f.name))
            for f in fields(self)
        }


@dataclass(kw_only=True)
class Effect(Model):
    type: str
    attack: int = 0
    defense: int = 0
    power: int = 0
    knowledge: int = 0
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Leave out the bonuses that are 0, and an empty description."""
        return {key: value for key, value in super().to_dict().items() if value}


@dataclass(kw_only=True)
class Artifact(Model):
    name: str
    slot: str
    artifact_class: str = field(metadata={"json": "class"})
    cost: int | None
    effect: list[Effect] = field(default_factory=list)
    combo: str = ""
    url: str = ""
    image_file: str = ""

    def all_image_files(self) -> list[str]:
        return [self.image_file] if self.image_file else []


@dataclass(kw_only=True)
class DwellingUnit(Model):
    name: str
    level: int
    cost: str
    growth: int


@dataclass(kw_only=True)
class ExternalDwelling(Model):
    name: str
    guarded_by: str
    town: str
    units: list[DwellingUnit] = field(default_factory=list)
    url: str = ""
    image_file: str = ""
    visiting_scheme_image_file: str = ""

    def all_image_files(self) -> list[str]:
        return [f for f in (self.image_file, self.visiting_scheme_image_file) if f]


@dataclass(kw_only=True)
class Creature(Model):
    name: str
    town: str
    # E.g. "1", or "1+" for an upgrade, or "3++" for a second upgrade.
    level: str
    attack: int
    defense: int
    damage_min: int
    damage_max: int
    health: int
    speed: int
    growth: int
    # Weekly growth with all growth buildings of the town. None if the wiki lists none.
    growth_max: int | None = None
    cost: str
    special: str = ""
    url: str = ""
    image_file: str = ""
    portrait_image_file: str = ""

    def all_image_files(self) -> list[str]:
        return [image for image in (self.image_file, self.portrait_image_file) if image]


@dataclass(kw_only=True)
class AdventureMapObject(Model):
    name: str
    environment: str = LAND
    description: str
    url: str = ""
    image_files: list[str] = field(default_factory=list)
    visiting_scheme_image_files: list[str] = field(default_factory=list)

    def all_image_files(self) -> list[str]:
        return self.image_files + self.visiting_scheme_image_files


@dataclass(kw_only=True)
class SkillLevel(Model):
    # "Basic", "Advanced" or "Expert".
    level: str
    description: str
    image_file: str = ""


@dataclass(kw_only=True)
class SecondarySkill(Model):
    name: str
    url: str = ""
    levels: list[SkillLevel] = field(default_factory=list)

    def all_image_files(self) -> list[str]:
        return [level.image_file for level in self.levels if level.image_file]


@dataclass(kw_only=True)
class SpellEffect(Model):
    # "Basic", "Advanced" or "Expert".
    type: str
    effect: str


@dataclass(kw_only=True)
class Spell(Model):
    name: str
    # "All", "Air Magic", "Earth Magic", "Fire Magic" or "Water Magic".
    school: str
    # "Combat Damage", "Combat Utility" or "Adventure Map".
    spell_type: str = field(metadata={"json": "type"})
    # E.g. "1st".
    level: str
    # Spell points, as the wiki gives them, e.g. "5/4".
    cost: str
    duration: str
    effects: list[SpellEffect] = field(default_factory=list)
    url: str = ""
    image_file: str = ""

    def all_image_files(self) -> list[str]:
        return [self.image_file] if self.image_file else []


@dataclass(kw_only=True)
class WarMachine(Model):
    name: str
    attack: int
    defense: int
    shots: int
    # E.g. "0", or a formula such as "(4–7) * (hero's attack + 1)".
    damage: str
    health: int
    # E.g. "1500 gold", or "N/A".
    cost: str
    special: str = ""
    url: str = ""
    image_file: str = ""

    def all_image_files(self) -> list[str]:
        return [self.image_file] if self.image_file else []


@dataclass(kw_only=True)
class HeroSkill(Model):
    name: str
    # "Basic", "Advanced" or "Expert".
    level: str


@dataclass(kw_only=True)
class Hero(Model):
    name: str
    race: str
    # "Male" or "Female".
    gender: str
    hero_class: str = field(metadata={"json": "class"})
    town: str
    attack: int
    defense: int
    power: int
    knowledge: int
    # Movement points on the first day.
    movement: int
    specialty: str
    skills: list[HeroSkill] = field(default_factory=list)
    spells: list[str] = field(default_factory=list)
    # A stack each, e.g. "12–24 Centaur".
    starter_army: list[str] = field(default_factory=list)
    url: str = ""
    image_file: str = ""

    def all_image_files(self) -> list[str]:
        return [self.image_file] if self.image_file else []
