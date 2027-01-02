"""Scrape the HoMM3 external dwellings from heroes.thelazy.net into
output/externalDwellings.json, and download each dwelling's image and visiting scheme
into output/images/externalDwellings. Animated dwelling images are converted to GIF."""

import re
import urllib.parse
from dataclasses import replace

from homm3_scraper.images import webp_to_gif
from homm3_scraper.models import DwellingUnit, ExternalDwelling
from homm3_scraper.wiki import (
    BASE_URL,
    EDITION_ICONS,
    PARSE_ERRORS,
    Dataset,
    download_image,
    fetch_soup,
    find_table,
    format_cost,
    image_filename,
    remove_sod_content,
    warn_unused,
)

PAGE_URL = f"{BASE_URL}/index.php/Creature_dwelling"
# Folder of the images, relative to the output directory as in the JSON.
IMAGE_PATH = "images/externalDwellings"

COLUMNS = (
    "Town",
    "Dwelling",
    "Guards",
    "Unit",
    "Level",
    "Growth",
    "Unit cost",
    "Visiting scheme",
)

# Incorrect table rows to ignore, as (dwelling name, town).
IGNORED = {
    # Only the Neutral entry is correct.
    ("Thatched Hut", "Factory"),
}

# Dwellings that are incorrect on the wiki page, by name. All table rows with that name
# are ignored and replaced by the single definition given here.
CORRECTIONS = {
    dwelling.name: dwelling
    for dwelling in [
        # The wiki lists it twice, as a Tower and a Neutral dwelling with two units each.
        ExternalDwelling(
            name="Golem Factory",
            guarded_by="9x Gold Golem, 6x Diamond Golem",
            town="Neutral",
            units=[
                DwellingUnit(name="Stone Golem", level=3, cost="150 gold", growth=6),
                DwellingUnit(name="Iron Golem", level=3, cost="200 gold", growth=6),
                DwellingUnit(name="Gold Golem", level=5, cost="500 gold", growth=3),
                DwellingUnit(name="Diamond Golem", level=6, cost="750 gold", growth=2),
            ],
            url=f"{BASE_URL}/index.php/Golem_Factory",
            image_file=f"{IMAGE_PATH}/Golem_Factory-dwelling.webp",
            visiting_scheme_image_file=f"{IMAGE_PATH}/Golem_Factory-dwelling_(vs).png",
        ),
    ]
}


def lines_with_icons(td) -> list[str]:
    """Split a cell into its non-empty <br>-separated lines.

    Images (unit portraits, resource icons) are replaced by their alt text, except
    for edition icons, which are ignored.
    """
    parts = []
    for node in td.descendants:
        if node.name == "br":
            parts.append("\n")
        elif node.name == "img":
            alt = node.get("alt", "")
            if alt not in EDITION_ICONS:
                parts.append(f" {alt} ")
        elif isinstance(node, str):
            # Newlines in the HTML source are not line breaks.
            parts.append(re.sub(r"\s+", " ", node))
    lines = (re.sub(r"\s+", " ", line).strip() for line in "".join(parts).split("\n"))
    return [line for line in lines if line]


def parse_town(td) -> str:
    """The town is only shown as an image: its name is in the "data-link" attribute, or
    for "Neutral" in the title of a regular link."""
    tag = td.select_one("[data-link], a[title]")
    return tag.get("data-link") or tag["title"]


def parse_guards(td) -> str:
    """E.g. "3x Green Dragon", or "9x Gold Golem, 6x Diamond Golem"."""
    guards = []
    for line in lines_with_icons(td):
        # Portraits can have a disambiguated name, e.g. "Mammoth (HotA) x6".
        match = re.fullmatch(r"(.+?)(?: \([^)]*\))? x\s*(\d+)", line)
        guards.append(f"{match[2]}x {match[1]}" if match else line)
    return ", ".join(guards)


def parse_unit_names(td) -> list[str]:
    """Units are normally text links; "Elemental Conflux" shows only portraits."""
    names = [a.get_text(strip=True) for a in td.find_all("a")]
    names = [name for name in names if name]
    return names or [img["alt"] for img in td.find_all("img", alt=True)]


def parse_numbers(td) -> list[int]:
    """One number per line, e.g. "+14" -> [14]; an upgraded unit's level "3+" -> [3]."""
    return [int(re.search(r"\d+", line)[0]) for line in lines_with_icons(td)]


def parse_unit_costs(td, unit_count: int) -> list[str]:
    """One cost per unit, e.g. ["2400 gold, 1 crystal"].

    With a single unit the lines are the different resources of its cost; with
    several units there is one line per unit.
    """
    lines = []
    for line in lines_with_icons(td):
        match = re.fullmatch(r"(\d+) (.+)", line)
        lines.append(format_cost(match[1], match[2]) if match else line.lower())
    costs = lines if unit_count > 1 else [", ".join(lines)]
    return ["Free" if cost == "free" else cost for cost in costs]


def parse_image(td) -> tuple[str, str]:
    """The file path (relative to the output directory) and URL of a cell's first image.

    Dwellings with several looks, e.g. "Nix Fort", have one picture and one visiting
    scheme for each, in the same order: keeping the first of each makes them match.
    """
    # Most pictures are "Media:" links which the site turns into images with
    # JavaScript; the others, and all visiting schemes, are regular <img> tags.
    image = td.select_one("a.internal[href], img[src]")
    path = image.get("src") or image["href"]
    return f"{IMAGE_PATH}/{image_filename(path)}", urllib.parse.urljoin(BASE_URL, path)


def parse_row(tr, columns) -> tuple[ExternalDwelling, str, str]:
    """Parse a row into its dwelling, the image URL and the visiting scheme URL."""
    # Stats and images that differ between editions are listed as HotA first, then
    # SoD. Keep the first one throughout, so that stats and image match.
    remove_sod_content(tr)

    tds = tr.find_all("td", recursive=False)
    town_td, dwelling_td, guards_td, unit_td, level_td, growth_td, cost_td, scheme_td = (
        tds[columns[column]] for column in COLUMNS
    )

    image_file, image_url = parse_image(dwelling_td)
    scheme_file, scheme_url = parse_image(scheme_td)

    link = dwelling_td.select("a[href]:not(.internal)")[-1]
    name = link.get_text(strip=True)
    if not name:
        raise ValueError("dwelling has no name")

    unit_names = parse_unit_names(unit_td)
    units = [
        DwellingUnit(name=unit_name, level=level, cost=cost, growth=growth)
        for unit_name, level, cost, growth in zip(
            unit_names,
            parse_numbers(level_td),
            parse_unit_costs(cost_td, len(unit_names)),
            parse_numbers(growth_td),
            strict=True,
        )
    ]
    if not units:
        raise ValueError(f"{name} has no units")

    dwelling = ExternalDwelling(
        name=name,
        guarded_by=parse_guards(guards_td),
        town=parse_town(town_td),
        units=units,
        url=urllib.parse.urljoin(BASE_URL, link["href"]),
        image_file=image_file,
        visiting_scheme_image_file=scheme_file,
    )
    return dwelling, image_url, scheme_url


def download_images(
    session, output_dir, dwelling: ExternalDwelling, image_url, scheme_url
) -> ExternalDwelling:
    """Download the dwelling's images. Return the dwelling, with its image pointing to a
    GIF if it is animated."""
    image = output_dir / dwelling.image_file
    download_image(session, image_url, image)
    download_image(session, scheme_url, output_dir / dwelling.visiting_scheme_image_file)
    gif = webp_to_gif(image)
    if gif is None:
        return dwelling
    return replace(dwelling, image_file=gif.relative_to(output_dir).as_posix())


def scrape(session, output_dir, limit=None) -> list[ExternalDwelling]:
    table, columns = find_table(fetch_soup(session, PAGE_URL), COLUMNS, PAGE_URL)
    rows = table.find_all("tr")[1:][:limit]

    dwellings: list[ExternalDwelling] = []
    corrected: dict[str, ExternalDwelling] = {}
    ignored: set[tuple[str, str]] = set()
    for number, tr in enumerate(rows, start=1):
        try:
            dwelling, image_url, scheme_url = parse_row(tr, columns)
        except PARSE_ERRORS as exc:
            DATASET.skip_row(number, f"could not parse it: {exc}")
            continue
        if (dwelling.name, dwelling.town) in IGNORED:
            ignored.add((dwelling.name, dwelling.town))
            DATASET.log_row("IGNORED", number, f"{dwelling.name} ({dwelling.town})")
            continue
        if dwelling.name in CORRECTIONS:
            dwelling = CORRECTIONS[dwelling.name]
            corrected[dwelling.name] = download_images(
                session, output_dir, dwelling, image_url, scheme_url
            )
            DATASET.log_row("CORRECTED", number, dwelling.name)
        else:
            dwellings.append(download_images(session, output_dir, dwelling, image_url, scheme_url))
            DATASET.log_row("PROCESSED", number, dwelling.name)

    if limit is None:
        warn_unused("IGNORED", IGNORED, ignored)
        warn_unused("CORRECTIONS", CORRECTIONS, corrected)
    dwellings.extend(corrected.values())
    return dwellings


DATASET = Dataset(
    name="external-dwellings",
    label="external dwellings",
    json_key="externalDwellings",
    image_path=IMAGE_PATH,
    log_emoji="🛖",
    log_tag="EXTERNAL_DWELLING",
    scrape=scrape,
)
