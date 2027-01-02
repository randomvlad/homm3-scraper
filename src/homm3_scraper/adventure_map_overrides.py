"""Exceptions to what the wiki gives for adventure map objects: those to leave out, rename or
replace, and how to treat the images of others. Used by scrape_adventure_map_objects.py,
which warns about entries that match nothing on the wiki."""

from homm3_scraper.models import LAND, SUBTERRANEAN, WATER, AdventureMapObject
from homm3_scraper.wiki import BASE_URL

# Folder of the images, relative to the output directory as in the JSON.
IMAGE_PATH = "images/adventureMapObjects"

# Table rows to ignore, by object name on the wiki.
IGNORED = {
    "Artifact",
    "Creature dwelling",
    "Event",
    # Superseded by "Hill Fort (New)".
    "Hill Fort",
}
# Object name on the wiki -> name to save.
RENAMED = {"Hill Fort (New)": "Hill Fort"}
# Object name -> text to remove from its description. Redundant once the object is split
# into one object for each environment.
REMOVED_TEXT = {"Portal Two Way": "Has a special appearance for water terrain."}

# Objects found only on water. Their images are not named after the environment.
WATER_OBJECTS = {
    "Altar of Mana",
    "Beholders' Sanctuary",
    "Boat",
    "Buoy",
    "Derelict Ship",
    "Flotsam",
    "Jetsam",
    "Mermaids",
    "Observation Tower",
    "Observatory",
    "Ocean Bottle",
    "Sea Barrel",
    "Sea Chest",
    "Seafaring Academy",
    "Shipwreck",
    "Shipwreck Survivor",
    "Sirens",
    "Temple of the Sea",
    "Vial of Mana",
    "Whirlpool",
}

# Objects to save as given here instead of as parsed, by name. Their images must be in
# the table row.
REPLACEMENTS = {
    # Its row covers a cartographer for each environment in a single description.
    "Cartographer": [
        AdventureMapObject(
            name="Cartographer",
            environment=environment,
            description=f"Reveal all the {environment.lower()} tiles for a cost of 10,000 Gold.",
            url=f"{BASE_URL}/index.php/Cartographer",
            image_files=[f"{IMAGE_PATH}/{image}.webp"],
            visiting_scheme_image_files=[f"{IMAGE_PATH}/{scheme}.png"],
        )
        for environment, image, scheme in [
            (LAND, "Cartographer", "Cartographer_(vs)"),
            (WATER, "Cartographer_(water)", "Cartographer_(water)_(HotA)_(vs)"),
            (SUBTERRANEAN, "Cartographer_(subterranean)", "Cartographer_(subterranean)_(vs)"),
        ]
    ],
}

# Objects whose image is replaced by another one, by name: URL of the image. Their row
# images show several variants of the object in turn, these an animation of one.
IMAGE_REPLACEMENTS = {
    "Crypt": f"{BASE_URL}/images/3/38/Crypt.webp",
    "Ivory Tower": f"{BASE_URL}/images/f/f0/Ivory_Tower.webp",
}

# Objects whose images are kept as WebP instead of being converted to GIF, by name or by
# (name, environment). Most of their images show several variants of the object in turn,
# e.g. "Black_Tower_3in1.webp", rather than an animation.
STILL_IMAGES = {
    "Abandoned Mine",
    "Black Tower",
    "Boat",
    "Border Gate",
    "Border Guard",
    ("Cartographer", LAND),
    ("Cartographer", SUBTERRANEAN),
    "Churchyard",
    ("Garrison", LAND),
    "Hill Fort",
    "Keymaster's Tent",
    "Obelisk",
    ("Pandora's Box", LAND),
    ("Prison", LAND),
    "Resource Mercury",
    "Resource Ore",
    "Resource Sulfur",
    "Resource Wood",
    ("Seer's Hut", LAND),
    ("Shrine of Magic Gesture", WATER),
    ("Shrine of Magic Incantation", WATER),
    ("Shrine of Magic Thought", WATER),
    "Subterranean Gate",
    "Town",
    "Trading Post",
}

# Objects whose visiting schemes are not saved, by name or by (name, environment). They
# are 1x1 objects, where it is obvious where to visit them.
NO_VISITING_SCHEME = {
    "Airship",
    "Ancient Lamp",
    "Black Tower",
    "Border Guard",
    "Buoy",
    "Campfire",
    "Dragon Fly Hive",
    "Eye of the Magi",
    "Flotsam",
    "Fountain of Fortune",
    "Garden of Revelation",
    "Gazebo",
    "Grave",
    "Hut of the Magi",
    "Idol of Fortune",
    "Jetsam",
    "Learning Stone",
    "Lighthouse",
    "Magic Well",
    "Monolith One Way Entrance",
    "Monolith One Way Exit",
    "Monolith Two Way",
    "Obelisk",
    "Ocean Bottle",
    "Pandora's Box",
    "Pillar of Fire",
    "Quest Guard",
    "Red Tower",
    "Redwood Observatory",
    "Scholar",
    ("School of Magic", LAND),
    "Sea Barrel",
    "Sea Chest",
    ("Seer's Hut", LAND),
    "Shipwreck Survivor",
    "Shrine of Magic Gesture",
    "Shrine of Magic Incantation",
    "Shrine of Magic Mystery",
    "Shrine of Magic Thought",
    "Sign",
    "Spell Scroll",
    "Star Axis",
    "Treasure Chest",
    "Tree of Knowledge",
    "Vial of Mana",
    "Watering Place",
    "Windmill",
    "Witch Hut",
    "Wolf Raider Picket",
}
