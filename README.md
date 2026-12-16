![homm3-scraper: Heroes of Might and Magic III wiki data scraper](docs/banner.webp)

# homm3-scraper

Scrapes Heroes of Might and Magic III game data from the [Heroes 3 wiki](https://heroes.thelazy.net) into JSON, along with the matching images.

| Dataset | Source page | Items |
| --- | --- | --- |
| Artifacts | [List of artifacts](https://heroes.thelazy.net/index.php/List_of_artifacts) | 156 |
| External dwellings | [Creature dwelling](https://heroes.thelazy.net/index.php/Creature_dwelling) | 106 |

Both include Horn of the Abyss content. Item counts are as of December 2026.

## Usage

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14+.

```sh
uv sync
uv run python -m homm3_scraper.scrape_artifacts
uv run python -m homm3_scraper.scrape_external_dwellings
```

Pass `--limit N` to process only the first N table rows, which is handy for a quick test.

Results are written to `output/`, which is git-ignored:

```
output/
├── artifacts.json
├── externalDwellings.json
└── images/
    ├── artifacts/
    └── externalDwellings/
```

Each run overwrites the JSON file. Images that already exist are not downloaded again, so delete them to force a refresh.

## Data format

Each file has one top-level key (`artifacts` or `externalDwellings`) holding `generatedOn` (UTC timestamp), `count` and `items`.

### Artifact

```json
{
  "name": "Centaur's Axe",
  "expansionId": "1",
  "slot": "Weapon",
  "class": "Treasure",
  "cost": 2000,
  "effect": [{ "type": "primary_skill", "attack": 2 }],
  "combo": "",
  "url": "https://heroes.thelazy.net/index.php/Centaur%27s_Axe",
  "imageFile": "images/artifacts/Artifact_Centaur's_Axe.gif"
}
```

- `expansionId`: `1` Restoration of Erathia, `2` Armageddon's Blade, `3` The Shadow of Death, `5` Horn of the Abyss
- `cost`: gold, or `null` if the wiki lists none
- `effect`: `primary_skill` entries combine all attack, defense, power and knowledge bonuses, omitting zeros; `text` entries hold any other effect in `description`
- `combo`: the wiki's note on combination artifacts, e.g. `Part of Armor of the Damned`
- `imageFile`: relative to `output/`

### External dwelling

```json
{
  "name": "Dragon Cliffs",
  "guardedBy": "Green Dragon x 3",
  "town": "Rampart",
  "units": [
    { "name": "Green Dragon", "level": 7, "cost": "2400 gold, 1 crystal", "growth": 1 }
  ],
  "url": "https://heroes.thelazy.net/index.php/Dragon_Cliffs",
  "imageFile": "images/externalDwellings/Dragon_Cliffs-dwelling.webp"
}
```

- `town`: `Neutral` for dwellings that belong to no town
- `units[].cost`: cost per unit, or `Free`
- `imageFile`: relative to `output/`

Where stats differ between editions, the Horn of the Abyss values are used. A few wiki rows known to be wrong are skipped or replaced; see `IGNORED` and `CORRECTIONS` in [`scrape_external_dwellings.py`](src/homm3_scraper/scrape_external_dwellings.py).

## Credits

Data and images come from the [Heroes 3 wiki](https://heroes.thelazy.net) and its contributors. Heroes of Might and Magic is a trademark of Ubisoft. This is an unofficial fan project.
