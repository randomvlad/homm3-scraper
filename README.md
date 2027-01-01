![homm3-scraper: Heroes of Might and Magic III wiki data scraper](docs/banner.webp)

# homm3-scraper

Scrapes Heroes of Might and Magic III game data from the [Heroes 3 wiki](https://heroes.thelazy.net) into JSON, along with the matching images.

| Dataset | Source page | Items |
| --- | --- | --- |
| Artifacts | [List of artifacts](https://heroes.thelazy.net/index.php/List_of_artifacts) | 156 |
| External dwellings | [Creature dwelling](https://heroes.thelazy.net/index.php/Creature_dwelling) | 106 |
| Adventure map objects | [List of adventure map objects](https://heroes.thelazy.net/index.php/List_of_adventure_map_objects) | 179 |
| Creatures | [List of creatures](https://heroes.thelazy.net/index.php/List_of_creatures) | 189 |
| Secondary skills | [Secondary skill](https://heroes.thelazy.net/index.php/Secondary_skill) | 30 |
| Spells | [List of spells](https://heroes.thelazy.net/index.php/List_of_spells) | 70 |
| War machines | [War Machine](https://heroes.thelazy.net/index.php/War_Machine) | 5 |
| Heroes | [List of heroes](https://heroes.thelazy.net/index.php/List_of_heroes) | 200 |

All include Horn of the Abyss content. Item counts are as of December 2026.

## Usage

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14+.

```sh
uv sync
uv run homm3-scraper                                # all datasets
uv run homm3-scraper artifacts                      # one dataset
uv run homm3-scraper artifacts external-dwellings   # several
```

Datasets: `all` (the default), `artifacts`, `external-dwellings`, `adventure-map-objects`, `creatures`, `secondary-skills`, `spells`, `war-machines`, `heroes`. `uv run python -m homm3_scraper` works the same way.

Pass `--limit N` to process only the first N table rows of each dataset, which is handy for a quick test.

If a dataset fails, the others still run, and the command exits with status 1.

Results are written to `output/`, which is git-ignored:

```
output/
├── artifacts.json
├── externalDwellings.json
├── adventureMapObjects.json
├── creatures.json
├── secondarySkills.json
├── spells.json
├── warMachines.json
├── heroes.json
└── images/
    ├── artifacts/
    ├── externalDwellings/
    ├── adventureMapObjects/
    ├── creatures/
    ├── secondarySkills/
    ├── spells/
    ├── warMachines/
    └── heroes/
```

Each run overwrites the JSON file of each dataset it scrapes. Images that already exist are not downloaded again, so delete them to force a refresh.

PNG images are set to 72 DPI, their EXIF removed, as some on the wiki have a high DPI that makes macOS (and the Alfred workflow) show them smaller. This applies to images already downloaded too. WebP and GIF images carry no DPI.

### Deploying to the Alfred workflow

```sh
uv run scripts/deploy_to_alfred.py --dry-run   # show what would change
uv run scripts/deploy_to_alfred.py
```

Copies every `output/*.json` file, and only the images they reference, into `workflow/data/` of the alfred-homm3 repository. That repository is found at `--alfred-dir`, else at `$ALFRED_HOMM3_DIR`, else next to this one. Only new or changed files are copied. Images that are in the workflow's image folders but no longer referenced (such as WebP images replaced by GIFs) are removed. If a referenced image is missing from `output/`, nothing is copied. Afterwards, run `python3 scripts/build_data.py` in alfred-homm3.

## Data format

Each file has one top-level key (`artifacts`, `externalDwellings`, `adventureMapObjects`, `creatures`, `secondarySkills`, `spells`, `warMachines` or `heroes`) holding `generatedOn` (UTC timestamp), `count` and `items`.

### Artifact

```json
{
  "name": "Centaur's Axe",
  "slot": "Weapon",
  "class": "Treasure",
  "cost": 2000,
  "effect": [{ "type": "primary_skill", "attack": 2 }],
  "combo": "",
  "url": "https://heroes.thelazy.net/index.php/Centaur%27s_Axe",
  "imageFile": "images/artifacts/Artifact_Centaur's_Axe.gif"
}
```

- `cost`: gold, or `null` if the wiki lists none
- `effect`: `primary_skill` entries combine all attack, defense, power and knowledge bonuses, omitting zeros; `text` entries hold any other effect in `description`
- `combo`: the wiki's note on combination artifacts, e.g. `Part of Armor of the Damned`
- `imageFile`: relative to `output/`

### External dwelling

```json
{
  "name": "Dragon Cliffs",
  "guardedBy": "3x Green Dragon",
  "town": "Rampart",
  "units": [
    { "name": "Green Dragon", "level": 7, "cost": "2400 gold, 1 crystal", "growth": 1 }
  ],
  "url": "https://heroes.thelazy.net/index.php/Dragon_Cliffs",
  "imageFile": "images/externalDwellings/Dragon_Cliffs-dwelling.webp",
  "visitingSchemeImageFile": "images/externalDwellings/Dragon_Cliffs-dwelling_(vs).png"
}
```

- `town`: `Neutral` for dwellings that belong to no town
- `units[].cost`: cost per unit, or `Free`
- `imageFile`, `visitingSchemeImageFile`: relative to `output/`
- `imageFile` of an animated dwelling is a GIF converted from the wiki's WebP (kept next to it), as the Alfred workflow shows WebP as a still image. GIF pixels are opaque or fully transparent, so the translucent shadows are made opaque in the color they have over the workflow's dark leather background; see `LEATHER_BACKGROUND` in [`images.py`](src/homm3_scraper/images.py). The GIFs are made again on every run.

Where stats differ between editions, the Horn of the Abyss values are used. A few wiki rows known to be wrong are skipped or replaced; see `IGNORED` and `CORRECTIONS` in [`scrape_external_dwellings.py`](src/homm3_scraper/scrape_external_dwellings.py).

### Adventure map object

```json
{
  "name": "Cartographer",
  "environment": "Land",
  "description": "Reveal all the land tiles for a cost of 10,000 Gold.",
  "url": "https://heroes.thelazy.net/index.php/Cartographer",
  "imageFiles": ["images/adventureMapObjects/Cartographer.webp"],
  "visitingSchemeImageFiles": ["images/adventureMapObjects/Cartographer_(vs).png"]
}
```

- `environment`: `Land`, `Water` or `Subterranean`; an object found in several environments has one item for each
- `description`: Horn of the Abyss text, with a newline between lines
- `imageFiles`, `visitingSchemeImageFiles`: relative to `output/`
- `imageFiles` of an animated object are GIFs converted from the wiki's WebP, the same way as for external dwellings (see above). Objects whose WebP shows a different variant in each frame instead of an animation, such as `Black_Tower_3in1.webp`, keep their WebP; see `STILL_IMAGES`. Crypt and Ivory Tower use an animated image in place of the one in their row; see `IMAGE_REPLACEMENTS`.

Rows that the scraper skips, renames or replaces are listed in `IGNORED`, `RENAMED` and `REPLACEMENTS` in [`scrape_adventure_map_objects.py`](src/homm3_scraper/scrape_adventure_map_objects.py).

### Creature

```json
{
  "name": "Gold Dragon",
  "town": "Rampart",
  "level": "7+",
  "attack": 27,
  "defense": 27,
  "damageMin": 40,
  "damageMax": 50,
  "health": 250,
  "speed": 16,
  "growth": 1,
  "growthMax": 2,
  "cost": "4000 gold, 2 crystal",
  "special": "Dragon, Flying, Breath attack, 1-4 lvl spells immunity",
  "url": "https://heroes.thelazy.net/index.php/Gold_Dragon",
  "imageFile": "images/creatures/Gold_Dragon_(HotA)_(adventure_map).gif",
  "portraitImageFile": "images/creatures/Gold_Dragon_(portrait).png"
}
```

- `town`: `Neutral` for creatures that belong to no town
- `level`: `+` marks an upgrade, `++` a second upgrade
- `growth`, `growthMax`: base and maximum weekly growth. The maximum is the "Max Gr" column of [Comparison of All Creatures](https://heroes.thelazy.net/index.php/Comparison_of_All_Creatures), or `null` if the creature is not listed there
- `cost`: cost per unit
- `imageFile`: the adventure map image from [Category:Adventure Map Creature webp](https://heroes.thelazy.net/index.php?title=Category:Adventure_Map_Creature_webp), preferring the Horn of the Abyss version. Creatures without one (those of Bulwark) get the image made from a map editor screenshot in `assets/creatures/` (see below), or else their portrait from [Category:Creature portraits](https://heroes.thelazy.net/index.php?title=Category:Creature_portraits). Relative to `output/`
- `imageFile` of an animated creature is a GIF converted from the wiki's WebP, the same way as for external dwellings (see above). The images made from map editor screenshots are still, and stay WebP.
- `portraitImageFile`: the 100 x 130 portrait from the creature's page, preferring the Horn of the Abyss version, merged with the background of its town that the wiki shows behind it. Empty if the page has none. Relative to `output/`. The two images it is made from are kept in `output/images/creatures/portrait-sources/`, and it is made again on every run

Where stats differ between editions, the Horn of the Abyss values are used, and rows shown only for The Shadow of Death are skipped.

#### Images from map editor screenshots

For creatures the wiki has no adventure map image for, `assets/creatures/` holds images made from screenshots of the HotA map editor, each showing the creature on snow terrain:

```sh
uv run scripts/convert_creature_screenshots.py
```

It reads `assets/creatures/screenshots/*.png`, named after the town, level and creature, e.g. `bulwark-lvl1+-kobold-foreman.png`, and writes e.g. `assets/creatures/Kobold_Foreman_(adventure_map).webp`: the creature on a transparent background, with its shadow in translucent black, like the wiki images. Unlike those, it is a single frame rather than an animation.

### Secondary skill

```json
{
  "name": "Archery",
  "url": "https://heroes.thelazy.net/index.php/Archery",
  "levels": [
    {
      "level": "Basic",
      "description": "Increases the damage done by range attacking creatures by 10%.",
      "imageFile": "images/secondarySkills/Basic_Archery_large.png"
    },
    {
      "level": "Advanced",
      "description": "Increases the damage done by range attacking creatures by 25%.",
      "imageFile": "images/secondarySkills/Advanced_Archery_large.png"
    },
    {
      "level": "Expert",
      "description": "Increases the damage done by range attacking creatures by 50%.",
      "imageFile": "images/secondarySkills/Expert_Archery_large.png"
    }
  ]
}
```

- `levels`: `Basic`, `Advanced` and `Expert`, in that order, from the table on the skill's page
- `description`: Horn of the Abyss text, with a newline between lines
- `imageFile`: relative to `output/`

### Spell

```json
{
  "name": "Haste",
  "school": "Air Magic",
  "type": "Combat Utility",
  "level": "1st",
  "cost": "6/5",
  "duration": "1 rnd/sp",
  "effects": [
    { "type": "Basic", "effect": "Increases the speed of the selected allied unit by 3." },
    { "type": "Advanced", "effect": "Increases the speed of the selected allied unit by 5." },
    { "type": "Expert", "effect": "Increases the speed of all allied units by 5." }
  ],
  "url": "https://heroes.thelazy.net/index.php/Haste",
  "imageFile": "images/spells/Haste.png"
}
```

- `school`: `All`, `Air Magic`, `Earth Magic`, `Fire Magic` or `Water Magic`
- `type`: `Combat Damage`, `Combat Utility` or `Adventure Map`, from the table the spell is listed in
- `level`, `cost`, `duration`: as the table on the spell's page gives them, except that a level is always an ordinal such as `3rd`
- `effects`: `Basic`, `Advanced` and `Expert`, in that order, from the table on the spell's page, with Horn of the Abyss values where they differ
- `imageFile`: relative to `output/`

### War machine

```json
{
  "name": "Cannon",
  "attack": 20,
  "defense": 10,
  "shots": 8,
  "damage": "(4–7) * (hero's attack + 1)",
  "health": 250,
  "cost": "3000 gold",
  "special": "War Machine. Shoots. Attacks siege walls.",
  "url": "https://heroes.thelazy.net/index.php/War_Machine",
  "imageFile": "images/warMachines/20250130224450!Creature_Cannon.png"
}
```

- `shots`: `0` for war machines that do not shoot
- `damage`: `0`, or the formula the wiki gives for war machines whose damage depends on the hero's attack
- `cost`: `N/A` for the Catapult, which cannot be bought
- `url`: the War Machine page, which describes all of them
- `imageFile`: from the URLs in `IMAGE_URLS` in [`scrape_war_machines.py`](src/homm3_scraper/scrape_war_machines.py), mostly earlier versions of the wiki's images. Relative to `output/`

Where stats differ between editions, the Horn of the Abyss values are used.

### Hero

```json
{
  "name": "Gem",
  "race": "Human",
  "gender": "Female",
  "class": "Druid",
  "town": "Rampart",
  "attack": 0,
  "defense": 2,
  "power": 1,
  "knowledge": 2,
  "movement": 1700,
  "specialty": "Receives a 5% per level bonus to bonus Health provided by the First Aid Tent.",
  "skills": [
    { "name": "First Aid", "level": "Basic" },
    { "name": "Wisdom", "level": "Basic" }
  ],
  "spells": ["Summon Boat or Bless (on maps with no water)"],
  "starterArmy": ["12–24 Centaur", "1 First Aid Tent", "2–4 Wood Elf"],
  "url": "https://heroes.thelazy.net/index.php/Gem",
  "imageFile": "images/heroes/Hero_Gem_(HotA).png"
}
```

- Each hero is read from the stat card on its page, and its town from the box of the town's heroes beside it
- `movement`: movement points on the first day
- `skills`: secondary skills, in the order the card gives them
- `spells`: empty for heroes that start without one. Gem's is replaced, as the card gives only Summon Boat; see `SPELL_REPLACEMENTS` in [`scrape_heroes.py`](src/homm3_scraper/scrape_heroes.py)
- `starterArmy`: one stack each, as the card gives it, without the chance of getting it when that is 100%
- `imageFile`: the portrait, preferring the Horn of the Abyss version. Relative to `output/`

Where stats differ between editions, the Horn of the Abyss values are used, and rows shown only for The Shadow of Death are skipped.

## Credits

Data and images come from the [Heroes 3 wiki](https://heroes.thelazy.net) and its contributors. Heroes of Might and Magic is a trademark of Ubisoft. This is an unofficial fan project.
