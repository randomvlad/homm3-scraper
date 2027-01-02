![homm3-scraper: Heroes of Might and Magic III wiki data scraper](docs/banner.webp)

# homm3-scraper

[![CI](https://github.com/randomvlad/homm3-scraper/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/randomvlad/homm3-scraper/actions/workflows/ci.yml)
[![codecov](https://codecov.io/github/randomvlad/homm3-scraper/graph/badge.svg)](https://codecov.io/github/randomvlad/homm3-scraper)
[![Python](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Frandomvlad%2Fhomm3-scraper%2Fmain%2Fpyproject.toml)](pyproject.toml)
[![License](https://img.shields.io/github/license/randomvlad/homm3-scraper)](LICENSE)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Powers alfred-homm3](https://img.shields.io/badge/powers-alfred--homm3-5C1F87?logo=alfred&logoColor=white)](https://github.com/randomvlad/alfred-homm3)

Scrapes Heroes of Might and Magic III game data from the [Heroes 3 wiki](https://heroes.thelazy.net) into JSON, along with the matching images.

This repository fetches and prepares the data for [alfred-homm3](https://github.com/randomvlad/alfred-homm3) workflow.

| Dataset | File | Source page | Items |
| --- | --- | --- | --- |
| 🏺 Artifacts | [artifacts.json](https://github.com/randomvlad/alfred-homm3/blob/main/workflow/data/artifacts.json) | [List of artifacts](https://heroes.thelazy.net/index.php/List_of_artifacts) | 156 |
| 🛖 External dwellings | [externalDwellings.json](https://github.com/randomvlad/alfred-homm3/blob/main/workflow/data/externalDwellings.json) | [Creature dwelling](https://heroes.thelazy.net/index.php/Creature_dwelling) | 106 |
| 📍 Adventure map objects | [adventureMapObjects.json](https://github.com/randomvlad/alfred-homm3/blob/main/workflow/data/adventureMapObjects.json) | [List of adventure map objects](https://heroes.thelazy.net/index.php/List_of_adventure_map_objects) | 179 |
| 🐉 Creatures | [creatures.json](https://github.com/randomvlad/alfred-homm3/blob/main/workflow/data/creatures.json) | [List of creatures](https://heroes.thelazy.net/index.php/List_of_creatures) | 189 |
| 🎓 Secondary skills | [secondarySkills.json](https://github.com/randomvlad/alfred-homm3/blob/main/workflow/data/secondarySkills.json) | [Secondary skill](https://heroes.thelazy.net/index.php/Secondary_skill) | 30 |
| 🔮 Spells | [spells.json](https://github.com/randomvlad/alfred-homm3/blob/main/workflow/data/spells.json) | [List of spells](https://heroes.thelazy.net/index.php/List_of_spells) | 70 |
| 🏹 War machines | [warMachines.json](https://github.com/randomvlad/alfred-homm3/blob/main/workflow/data/warMachines.json) | [War Machine](https://heroes.thelazy.net/index.php/War_Machine) | 5 |
| 🦸 Heroes | [heroes.json](https://github.com/randomvlad/alfred-homm3/blob/main/workflow/data/heroes.json) | [List of heroes](https://heroes.thelazy.net/index.php/List_of_heroes) | 200 |

All include Horn of the Abyss content. Item counts are as of Jan 2027.

## Usage

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14+.

```sh
uv sync
uv run homm3-scraper                                # all datasets
uv run homm3-scraper artifacts                      # one dataset
uv run homm3-scraper artifacts external-dwellings   # several

# A quick test: only the first 5 table rows, written elsewhere to keep the full data in output/
uv run homm3-scraper creatures --limit 5 --output-dir /tmp/homm3
```

Datasets: `all` (the default), `artifacts`, `external-dwellings`, `adventure-map-objects`, `creatures`, `secondary-skills`, `spells`, `war-machines`, `heroes`.

`uv run python -m homm3_scraper` works the same way.

Table rows that cannot be read, or whose page cannot be fetched, are skipped and listed at the end of the run. If a dataset fails, the others still run, and its JSON file is left as it was. Either way, the command exits with status 1.

## Output

Results are written to `output/` (configurable with `--output-dir`): a JSON file for each dataset, and its images in a folder of the same name, e.g. `output/spells.json` and `output/images/spells/`. See [Data format](docs/data-format.md) for the fields of each dataset.

- **JSON** files are overwritten on each run, also with `--limit`: unless it wrote to another folder, scrape the full dataset again before deploying, which refuses incomplete data.
- **Images** that already exist are not downloaded again, so delete them to force a refresh.
- **PNG images** are set to 72 DPI, their EXIF removed, as some on the wiki have a high DPI that makes macOS (and the Alfred workflow) show them smaller.

A few creatures have no adventure map image on the wiki, and use one made from a map editor screenshot instead; see [Images from map editor screenshots](docs/data-format.md#images-from-map-editor-screenshots).

## Validating the output

```sh
uv run scripts/validate_output.py
```

Lists what looks wrong in `output/`, and exits with status 1 if there is anything: datasets with fewer items than expected, empty fields, missing images, and heroes or dwellings with a creature, skill or spell that is not in its dataset. This also catches data from a run with `--limit` or with skipped rows.

## Deploying to the Alfred workflow

```sh
uv run scripts/deploy_to_alfred.py --dry-run   # show what would change
uv run scripts/deploy_to_alfred.py
```

Copies every `output/*.json` file, and only the images they reference, into `workflow/data/` of the [alfred-homm3](https://github.com/randomvlad/alfred-homm3) repository. That repository is found at `--alfred-dir`, else at `$ALFRED_HOMM3_DIR`, else next to this one. Only new or changed files are copied. Images that are in the workflow's image folders but no longer referenced (such as WebP images replaced by GIFs) are removed. The data is [validated](#validating-the-output) first, and nothing is changed if that finds problems; `--force` deploys anyway. If a referenced image is missing from `output/`, nothing is copied, even with `--force`. Afterwards, run `python3 scripts/build_data.py` in alfred-homm3.

## Development

```sh
uv run pytest                              # does not contact the wiki
uv run ruff check && uv run ruff format
uv run homm3-scraper heroes --cache        # keep the wiki's pages, to work on a parser
```

With `--cache`, pages are saved in `.cache/pages/` (git-ignored) and read from there on later runs with `--cache`, which takes seconds. They are kept until you delete that folder. Runs without it always fetch the current pages.

The tests run the scraper on the cut-down wiki pages in `tests/fixtures/pages/`, and compare the result with [`items-sample.json`](items-sample.json). If a change to a parser changes the output on purpose, update the sample to match.

## Credits

Data and images come from the [Heroes 3 wiki](https://heroes.thelazy.net) and its contributors. Heroes of Might and Magic is a trademark of Ubisoft. This is an unofficial fan project.

## License

The source code is available under the [MIT License](LICENSE). It does not cover game data, text or images, including those in `assets/` and `tests/fixtures/`, which belong to their respective owners.
