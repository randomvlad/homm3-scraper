"""Parsing of cells whose variants are not all in the saved pages."""

import pytest
from bs4 import BeautifulSoup

from homm3_scraper.models import LAND, SUBTERRANEAN, WATER, AdventureMapObject, Effect
from homm3_scraper.scrape_adventure_map_objects import (
    image_environment,
    parse_description,
    split_by_environment,
)
from homm3_scraper.scrape_artifacts import parse_effect_cell
from homm3_scraper.scrape_creatures import parse_cost
from homm3_scraper.scrape_external_dwellings import parse_guards, parse_unit_costs
from homm3_scraper.scrape_spells import parse_level


def td(html: str):
    return BeautifulSoup(f"<td>{html}</td>", "html.parser").td


def test_artifact_effects():
    cell = td("+2 Attack skill, +1 Defense skill<br/>+1 Luck, +1 Morale<p>+3 Attack skill</p>Flies")
    assert parse_effect_cell(cell) == [
        Effect(type="primary_skill", attack=5, defense=1),
        Effect(type="text", description="+1 Luck"),
        Effect(type="text", description="+1 Morale"),
        Effect(type="text", description="Flies"),
    ]


def test_effect_leaves_out_zeros():
    assert Effect(type="primary_skill", attack=2).to_dict() == {
        "type": "primary_skill",
        "attack": 2,
    }


def test_creature_cost():
    gold = td(
        '<img alt="The Shadow of Death"/> 4000 <img alt="Horn of the Abyss"/> <img alt="Gold"/>'
    )
    assert parse_cost(gold, td('2 <img alt="Gem"/>')) == "4000 gold, 2 gems"
    with pytest.raises(ValueError, match="no cost"):
        parse_cost(td(""))


def test_dwelling_costs():
    cell = td('2400 <img alt="Gold"/><br/>2 <img alt="Gem"/>')
    assert parse_unit_costs(cell, unit_count=1) == ["2400 gold, 2 gems"]
    assert parse_unit_costs(cell, unit_count=2) == ["2400 gold", "2 gems"]
    assert parse_unit_costs(td("Free"), unit_count=1) == ["Free"]


def test_dwelling_guards():
    cell = td('<img alt="Mammoth (HotA)"/> x6<br/><img alt="Gold Golem"/> x 9')
    assert parse_guards(cell) == "6x Mammoth, 9x Gold Golem"


@pytest.mark.parametrize(
    ("text", "level"), [("1", "1st"), ("3", "3rd"), ("5", "5th"), ("2nd",) * 2]
)
def test_spell_level(text, level):
    assert parse_level(text) == level


@pytest.mark.parametrize(
    ("html", "text"),
    [
        # An icon is named, unless the text after it does so.
        ('guarded by <img alt="Skeleton"/> x30', "Guarded by Skeleton x30"),
        ('<img alt="Battle Dwarf"/> Battle Dwarves', "Battle Dwarves"),
        ('10000 <img alt="Gold"/> .<br/>Ends. then', "10000 Gold.\nEnds. Then"),
        ("water, i.e. sea", "Water, i.e. sea"),
        ("gives Artifact (M)", "Gives Major Artifact"),
    ],
)
def test_map_object_description(html, text):
    assert parse_description(td(html)) == text


@pytest.mark.parametrize(
    ("name", "environment"),
    [
        ("School_of_Magic_(water).webp", WATER),
        ("Garrison_water.webp", WATER),
        ("Red_Two_Way_Sea_Portal.webp", WATER),
        ("Cartographer_(subterranean)_(vs).png", SUBTERRANEAN),
        ("Water_Wheel.webp", LAND),
        ("Subterranean_Gate.webp", LAND),
    ],
)
def test_image_environment(name, environment):
    assert image_environment(f"images/adventureMapObjects/{name}", LAND) == environment


def test_split_by_environment():
    def split(name, *images):
        objects = split_by_environment(
            AdventureMapObject(name=name, description="", image_files=list(images))
        )
        return [(item.environment, item.image_files) for item in objects]

    assert split("Garrison", "a.webp", "a_(water).webp") == [
        (LAND, ["a.webp"]),
        (WATER, ["a_(water).webp"]),
    ]
    assert split("Buoy", "Buoy.webp") == [(WATER, ["Buoy.webp"])]
    assert split("Sign") == [(LAND, [])]
