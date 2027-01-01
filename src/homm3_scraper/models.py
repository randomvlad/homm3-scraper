"""Data classes representing scraped artifacts, external dwellings, adventure map objects,
creatures, secondary skills, spells, war machines and heroes."""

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
            "slot": self.slot,
            "class": self.artifact_class,
            "cost": self.cost,
            "effect": [e.to_dict() for e in self.effect],
            "combo": self.combo,
            "url": self.url,
            "imageFile": self.image_file,
        }

    def all_image_files(self) -> list[str]:
        return [self.image_file] if self.image_file else []


@dataclass
class DwellingUnit:
    name: str
    level: int
    cost: str
    growth: int

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DwellingUnit:
        return cls(
            name=data["name"],
            level=data["level"],
            cost=data.get("cost", ""),
            growth=data["growth"],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "level": self.level,
            "cost": self.cost,
            "growth": self.growth,
        }


@dataclass
class ExternalDwelling:
    name: str
    guarded_by: str
    town: str
    units: list[DwellingUnit] = field(default_factory=list)
    url: str = ""
    image_file: str = ""
    visiting_scheme_image_file: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExternalDwelling:
        return cls(
            name=data["name"],
            guarded_by=data.get("guardedBy", ""),
            town=data.get("town", ""),
            units=[DwellingUnit.from_dict(u) for u in data.get("units", [])],
            url=data.get("url", ""),
            image_file=data.get("imageFile", ""),
            visiting_scheme_image_file=data.get("visitingSchemeImageFile", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "guardedBy": self.guarded_by,
            "town": self.town,
            "units": [u.to_dict() for u in self.units],
            "url": self.url,
            "imageFile": self.image_file,
            "visitingSchemeImageFile": self.visiting_scheme_image_file,
        }

    def all_image_files(self) -> list[str]:
        return [f for f in (self.image_file, self.visiting_scheme_image_file) if f]


@dataclass
class Creature:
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
    cost: str
    # Weekly growth with all growth buildings of the town. None if the wiki lists none.
    growth_max: int | None = None
    special: str = ""
    url: str = ""
    image_file: str = ""
    portrait_image_file: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Creature:
        return cls(
            name=data["name"],
            town=data.get("town", ""),
            level=data["level"],
            attack=data["attack"],
            defense=data["defense"],
            damage_min=data["damageMin"],
            damage_max=data["damageMax"],
            health=data["health"],
            speed=data["speed"],
            growth=data["growth"],
            cost=data.get("cost", ""),
            growth_max=data.get("growthMax"),
            special=data.get("special", ""),
            url=data.get("url", ""),
            image_file=data.get("imageFile", ""),
            portrait_image_file=data.get("portraitImageFile", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "town": self.town,
            "level": self.level,
            "attack": self.attack,
            "defense": self.defense,
            "damageMin": self.damage_min,
            "damageMax": self.damage_max,
            "health": self.health,
            "speed": self.speed,
            "growth": self.growth,
            "growthMax": self.growth_max,
            "cost": self.cost,
            "special": self.special,
            "url": self.url,
            "imageFile": self.image_file,
            "portraitImageFile": self.portrait_image_file,
        }

    def all_image_files(self) -> list[str]:
        return [image for image in (self.image_file, self.portrait_image_file) if image]


@dataclass
class AdventureMapObject:
    name: str
    description: str
    environment: str = "Land"
    url: str = ""
    image_files: list[str] = field(default_factory=list)
    visiting_scheme_image_files: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AdventureMapObject:
        return cls(
            name=data["name"],
            description=data.get("description", ""),
            environment=data.get("environment", "Land"),
            url=data.get("url", ""),
            image_files=list(data.get("imageFiles", [])),
            visiting_scheme_image_files=list(data.get("visitingSchemeImageFiles", [])),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "environment": self.environment,
            "description": self.description,
            "url": self.url,
            "imageFiles": self.image_files,
            "visitingSchemeImageFiles": self.visiting_scheme_image_files,
        }

    def all_image_files(self) -> list[str]:
        return self.image_files + self.visiting_scheme_image_files


@dataclass
class SkillLevel:
    # "Basic", "Advanced" or "Expert".
    level: str
    description: str
    image_file: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SkillLevel:
        return cls(
            level=data["level"],
            description=data.get("description", ""),
            image_file=data.get("imageFile", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "description": self.description,
            "imageFile": self.image_file,
        }


@dataclass
class SecondarySkill:
    name: str
    url: str = ""
    levels: list[SkillLevel] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SecondarySkill:
        return cls(
            name=data["name"],
            url=data.get("url", ""),
            levels=[SkillLevel.from_dict(level) for level in data.get("levels", [])],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "url": self.url,
            "levels": [level.to_dict() for level in self.levels],
        }

    def all_image_files(self) -> list[str]:
        return [level.image_file for level in self.levels if level.image_file]


@dataclass
class SpellEffect:
    # "Basic", "Advanced" or "Expert".
    type: str
    effect: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SpellEffect:
        return cls(type=data["type"], effect=data.get("effect", ""))

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.type, "effect": self.effect}


@dataclass
class Spell:
    name: str
    # "All", "Air Magic", "Earth Magic", "Fire Magic" or "Water Magic".
    school: str
    # "Combat Damage", "Combat Utility" or "Adventure Map".
    spell_type: str
    # E.g. "1st".
    level: str
    # Spell points, as the wiki gives them, e.g. "5/4".
    cost: str
    duration: str
    effects: list[SpellEffect] = field(default_factory=list)
    url: str = ""
    image_file: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Spell:
        return cls(
            name=data["name"],
            school=data.get("school", ""),
            spell_type=data.get("type", ""),
            level=data.get("level", ""),
            cost=data.get("cost", ""),
            duration=data.get("duration", ""),
            effects=[SpellEffect.from_dict(e) for e in data.get("effects", [])],
            url=data.get("url", ""),
            image_file=data.get("imageFile", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "school": self.school,
            "type": self.spell_type,
            "level": self.level,
            "cost": self.cost,
            "duration": self.duration,
            "effects": [e.to_dict() for e in self.effects],
            "url": self.url,
            "imageFile": self.image_file,
        }

    def all_image_files(self) -> list[str]:
        return [self.image_file] if self.image_file else []


@dataclass
class WarMachine:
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

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WarMachine:
        return cls(
            name=data["name"],
            attack=data["attack"],
            defense=data["defense"],
            shots=data["shots"],
            damage=data.get("damage", ""),
            health=data["health"],
            cost=data.get("cost", ""),
            special=data.get("special", ""),
            url=data.get("url", ""),
            image_file=data.get("imageFile", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "attack": self.attack,
            "defense": self.defense,
            "shots": self.shots,
            "damage": self.damage,
            "health": self.health,
            "cost": self.cost,
            "special": self.special,
            "url": self.url,
            "imageFile": self.image_file,
        }

    def all_image_files(self) -> list[str]:
        return [self.image_file] if self.image_file else []


@dataclass
class HeroSkill:
    name: str
    # "Basic", "Advanced" or "Expert".
    level: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HeroSkill:
        return cls(name=data["name"], level=data["level"])

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "level": self.level}


@dataclass
class Hero:
    name: str
    race: str
    # "Male" or "Female".
    gender: str
    hero_class: str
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

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Hero:
        return cls(
            name=data["name"],
            race=data.get("race", ""),
            gender=data.get("gender", ""),
            hero_class=data.get("class", ""),
            town=data.get("town", ""),
            attack=data["attack"],
            defense=data["defense"],
            power=data["power"],
            knowledge=data["knowledge"],
            movement=data["movement"],
            specialty=data.get("specialty", ""),
            skills=[HeroSkill.from_dict(s) for s in data.get("skills", [])],
            spells=list(data.get("spells", [])),
            starter_army=list(data.get("starterArmy", [])),
            url=data.get("url", ""),
            image_file=data.get("imageFile", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "race": self.race,
            "gender": self.gender,
            "class": self.hero_class,
            "town": self.town,
            "attack": self.attack,
            "defense": self.defense,
            "power": self.power,
            "knowledge": self.knowledge,
            "movement": self.movement,
            "specialty": self.specialty,
            "skills": [s.to_dict() for s in self.skills],
            "spells": self.spells,
            "starterArmy": self.starter_army,
            "url": self.url,
            "imageFile": self.image_file,
        }

    def all_image_files(self) -> list[str]:
        return [self.image_file] if self.image_file else []
