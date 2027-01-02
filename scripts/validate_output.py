# /// script
# requires-python = ">=3.14"
# ///
"""Check the scraped data for signs that a dataset is incomplete or was parsed wrongly.

    uv run scripts/validate_output.py [--output-dir DIR]

Lists the problems found, and exits with status 1 if there are any:
- a JSON file that is missing, or has fewer items than expected
- a field that is missing or empty, if it is not in OPTIONAL
- items that are listed twice
- an image that is not on disk
- a creature, war machine, skill or spell that a hero or dwelling has, but its dataset does not
"""

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "output"

# Fewest items of each dataset: what the wiki had in December 2026. It can only gain items.
MIN_COUNTS = {
    "artifacts": 156,
    "externalDwellings": 106,
    "adventureMapObjects": 179,
    "creatures": 189,
    "secondarySkills": 30,
    "spells": 70,
    "warMachines": 5,
    "heroes": 200,
}
# Fields that can be empty or null, by dataset.
OPTIONAL = {
    "artifacts": {"combo", "cost"},
    "externalDwellings": {"guardedBy"},
    "adventureMapObjects": {"visitingSchemeImageFiles"},
    "creatures": {"special", "growthMax"},
    "heroes": {"spells"},
}
# Fields that tell apart items with the same name.
IDENTITY = ("name", "environment", "description")

# Keys whose values are image paths: "imageFile", "visitingSchemeImageFiles", ...
IMAGE_KEY = re.compile(r"(?i)imagefiles?$")
# A stack of a starting army, e.g. "12–24 Centaur" or "1 Ballista (50%)".
STACK = re.compile(r"\d+(?:–\d+)? (?P<unit>.+?)(?: \(\d+%\))?")


def image_files(node) -> list[str]:
    """Return the image paths found anywhere in an item."""
    if isinstance(node, list):
        return [image for value in node for image in image_files(value)]
    if not isinstance(node, dict):
        return []
    found = []
    for key, value in node.items():
        if IMAGE_KEY.search(key):
            found += value if isinstance(value, list) else [value]
        else:
            found += image_files(value)
    return [image for image in found if image]


def check_dataset(key: str, items: list[dict], output_dir: Path) -> list[str]:
    """Check the items of a dataset on their own."""
    problems = []
    if len(items) < MIN_COUNTS[key]:
        problems.append(f"{len(items)} items, expected at least {MIN_COUNTS[key]}")

    fields = dict.fromkeys(field for item in items for field in item)
    for item in items:
        for field in fields:
            # Not 0, which is a valid number.
            if item.get(field) in (None, "", []) and field not in OPTIONAL.get(key, ()):
                problems.append(f"{item.get('name')}: no {field}")
        for image in image_files(item):
            if not (output_dir / image).is_file():
                problems.append(f"{item.get('name')}: image not found: {image}")

    counts = Counter(tuple(item.get(field) for field in IDENTITY) for item in items)
    problems += [f"{identity[0]}: listed {n} times" for identity, n in counts.items() if n > 1]
    return [f"{key}: {problem}" for problem in problems]


def check_references(datasets: dict[str, list[dict]]) -> list[str]:
    """Check that what heroes and dwellings have is in the dataset it belongs to. Datasets that
    could not be read are left out."""
    names = {key: {item.get("name") for item in items} for key, items in datasets.items()}
    problems = []

    def check(owner: str, name: str, *keys: str):
        if all(key in names for key in keys) and not any(name in names[key] for key in keys):
            problems.append(f"{owner}: {name} is not in {' or '.join(keys)}")

    for dwelling in datasets.get("externalDwellings", []):
        for unit in dwelling.get("units", []):
            check(f"externalDwellings: {dwelling['name']}", unit["name"], "creatures")
    for hero in datasets.get("heroes", []):
        owner = f"heroes: {hero['name']}"
        for skill in hero.get("skills", []):
            check(owner, skill["name"], "secondarySkills")
        for spell in hero.get("spells", []):
            # E.g. "Summon Boat or Bless (on maps with no water)".
            for name in re.sub(r" \(.*\)$", "", spell).split(" or "):
                check(owner, name, "spells")
        for stack in hero.get("starterArmy", []):
            match = STACK.fullmatch(stack)
            check(owner, match["unit"] if match else stack, "creatures", "warMachines")
    return problems


def validate(output_dir: Path, keys: Iterable[str] = MIN_COUNTS) -> list[str]:
    """Return the problems found in the JSON files of output_dir, for all datasets or those
    given."""
    problems = []
    datasets = {}
    for key in keys:
        file = output_dir / f"{key}.json"
        try:
            data = json.loads(file.read_text(encoding="utf-8"))[key]
            datasets[key] = data["items"]
        except (OSError, ValueError, KeyError) as exc:
            problems.append(f"{key}: could not read {file}: {exc!r}")
            continue
        if data.get("count") != len(data["items"]):
            problems.append(f"{key}: count is {data.get('count')}, not {len(data['items'])}")
        problems += check_dataset(key, data["items"], output_dir)
    return problems + check_references(datasets)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=OUTPUT_DIR,
        help="folder with the JSON files and images (default: %(default)s)",
    )
    output_dir = parser.parse_args(argv).output_dir.expanduser()

    problems = validate(output_dir)
    for problem in problems:
        print(problem, file=sys.stderr)
    print(f"{len(problems)} problems found in {output_dir}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
