"""Runs the command on saved wiki pages."""

import json
import shutil
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from conftest import PAGES_DIR

from homm3_scraper.cli import DATASETS

SAMPLE = json.loads((Path(__file__).parents[1] / "items-sample.json").read_text(encoding="utf-8"))
# Items on the saved pages that are not in the sample. They share a row with one that is, or
# have a second row that must be left out.
EXTRA = {
    "external-dwellings": {"Thatched Hut"},
    "adventure-map-objects": {
        "Hill Fort",
        *(f"Resource {name}" for name in ("Ore", "Sulfur", "Mercury", "Crystal", "Gem", "Gold")),
    },
}


def read_items(tmp_path: Path, key: str) -> list[dict]:
    file = tmp_path / "output" / f"{key}.json"
    return json.loads(file.read_text(encoding="utf-8"))[key]["items"]


@pytest.fixture
def pages(tmp_path) -> Path:
    """A copy of the saved pages, to change."""
    return Path(shutil.copytree(PAGES_DIR, tmp_path / "pages"))


@pytest.mark.parametrize("name", DATASETS)
def test_output_matches_sample(scrape, tmp_path, name):
    """Covers rows to leave out too: those of SoD, and of the tables of exceptions."""
    assert scrape(name) == 0

    key = DATASETS[name].json_key
    scraped = read_items(tmp_path, key)
    items = {(item["name"], item.get("environment")): item for item in scraped}
    assert len(items) == len(scraped), "an item is listed twice"
    sample = {(item["name"], item.get("environment")): item for item in SAMPLE[key]["items"]}
    assert {item_name for item_name, _ in items.keys() - sample.keys()} == EXTRA.get(name, set())
    for item_key, expected in sample.items():
        # As JSON, to compare the order of the fields too.
        assert json.dumps(items[item_key], indent=2) == json.dumps(expected, indent=2)


def test_sample_counts():
    assert {key: data["count"] for key, data in SAMPLE.items()} == {
        key: len(data["items"]) for key, data in SAMPLE.items()
    }


def test_images_are_saved(scrape, tmp_path):
    scrape("creatures", "heroes")
    for key in ("creatures", "heroes"):
        for item in read_items(tmp_path, key):
            assert (tmp_path / "output" / item["imageFile"]).is_file()


def test_page_that_cannot_be_fetched_is_skipped(scrape, tmp_path, pages, caplog):
    (pages / "Gem.html").unlink()

    assert scrape("heroes", pages_dir=pages) == 1

    assert {hero["name"] for hero in read_items(tmp_path, "heroes")} == {"Eikthurn", "Vokial"}
    assert "Skipped rows of heroes: #" in caplog.text
    assert "Gem" in caplog.text


def test_row_that_cannot_be_parsed_is_skipped(scrape, tmp_path, pages):
    page = pages / "List_of_artifacts.html"
    soup = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
    soup.find("td").img.decompose()
    page.write_text(str(soup), encoding="utf-8")

    assert scrape("artifacts", pages_dir=pages) == 1
    assert [item["name"] for item in read_items(tmp_path, "artifacts")] == ["Vial of Dragon Blood"]


def test_dataset_fails_when_the_wiki_is_down(scrape, tmp_path, pages):
    scrape("heroes")
    before = read_items(tmp_path, "heroes")
    for name in ("Eikthurn", "Gem", "Vokial"):
        (pages / f"{name}.html").unlink()

    # The other dataset still runs, and the JSON of the one that failed is kept.
    assert scrape("heroes", "war-machines", pages_dir=pages) == 1
    assert read_items(tmp_path, "heroes") == before
    assert len(read_items(tmp_path, "warMachines")) == 5


def test_limit(scrape, tmp_path):
    assert scrape("war-machines", "--limit", "2") == 0
    assert len(read_items(tmp_path, "warMachines")) == 2
