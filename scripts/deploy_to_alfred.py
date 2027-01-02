# /// script
# requires-python = ">=3.14"
# ///
"""Copy the scraped data into the alfred-homm3 workflow: every output/*.json file, and the
images they reference, into <alfred-homm3>/workflow/data.

    uv run scripts/deploy_to_alfred.py [--alfred-dir DIR] [--dry-run] [--force]

The alfred-homm3 repository is found at --alfred-dir, else at $ALFRED_HOMM3_DIR, else next to
this repository (../alfred-homm3).

The data is checked with validate_output.py first. If it finds problems, such as a dataset with
too few items because it was scraped with --limit, nothing is changed, unless --force is given.

Only images that are new or changed are copied. Images in the workflow that no JSON file
references any more, such as the WebP images replaced by GIFs, are removed from the folders
the deployed images go into. Nothing is copied if a referenced image is missing from output/.

Run scripts/build_data.py in alfred-homm3 afterwards, to rebuild the panel's data.
"""

import argparse
import filecmp
import json
import os
import shutil
import sys
from pathlib import Path, PurePosixPath

from validate_output import MIN_COUNTS, image_files, validate

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output"
ALFRED_DIR_ENV = "ALFRED_HOMM3_DIR"
DEFAULT_ALFRED_DIR = ROOT.parent / "alfred-homm3"
# The workflow's data folder, within the alfred-homm3 repository.
DATA_SUBDIR = Path("workflow") / "data"


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0], formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--alfred-dir",
        type=Path,
        default=Path(os.environ.get(ALFRED_DIR_ENV, DEFAULT_ALFRED_DIR)),
        help=f"alfred-homm3 repository (default: ${ALFRED_DIR_ENV}, else {DEFAULT_ALFRED_DIR})",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="show what would change, without changing it"
    )
    parser.add_argument("--force", action="store_true", help="deploy even if the data has problems")
    return parser.parse_args(argv)


def check_image_path(image: str, json_file: Path) -> PurePosixPath:
    path = PurePosixPath(image)
    if path.is_absolute() or ".." in path.parts or path.parts[:1] != ("images",):
        sys.exit(f"{json_file.name}: image path outside output/images: {image}")
    return path


def main(argv=None) -> int:
    args = parse_args(argv)
    data_dir = args.alfred_dir.expanduser().resolve() / DATA_SUBDIR
    if not data_dir.is_dir():
        sys.exit(f"Not an alfred-homm3 repository, {data_dir} not found (see --alfred-dir)")

    json_files = sorted(OUTPUT_DIR.glob("*.json"))
    if not json_files:
        sys.exit(f"No JSON files in {OUTPUT_DIR}: run homm3-scraper first")

    # Only the datasets there are: those of the others in the workflow are kept.
    problems = validate(OUTPUT_DIR, [file.stem for file in json_files if file.stem in MIN_COUNTS])
    if problems:
        print(f"{len(problems)} problems in {OUTPUT_DIR}:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        if not args.force:
            print("Nothing deployed. Scrape the data again, or use --force.", file=sys.stderr)
            return 1

    images: set[PurePosixPath] = set()
    for json_file in json_files:
        document = json.loads(json_file.read_text(encoding="utf-8"))
        images |= {check_image_path(image, json_file) for image in image_files(document)}
    missing = sorted(str(image) for image in images if not (OUTPUT_DIR / image).is_file())
    if missing:
        print(f"{len(missing)} referenced images missing from {OUTPUT_DIR}:", file=sys.stderr)
        for image in missing:
            print(f"  {image}", file=sys.stderr)
        return 1

    prefix = "[dry run] " if args.dry_run else ""
    print(f"{prefix}Deploying to {data_dir}")

    copied = unchanged = 0
    for source in [*json_files, *(OUTPUT_DIR / image for image in sorted(images))]:
        relative = source.relative_to(OUTPUT_DIR)
        dest = data_dir / relative
        if dest.is_file() and filecmp.cmp(source, dest, shallow=False):
            unchanged += 1
            continue
        print(f"{prefix}{'update' if dest.exists() else 'add'}: {relative}")
        copied += 1
        if not args.dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)

    # Only within the folders the images go into, e.g. images/creatures, so that the images
    # of a dataset that has no JSON file in output/ are kept.
    image_dirs = {image.parent for image in images}
    removed = 0
    for image_dir in sorted(image_dirs):
        for dest in sorted((data_dir / image_dir).glob("*")):
            relative = PurePosixPath(dest.relative_to(data_dir).as_posix())
            if dest.is_file() and not dest.name.startswith(".") and relative not in images:
                print(f"{prefix}remove: {relative}")
                removed += 1
                if not args.dry_run:
                    dest.unlink()

    print(
        f"{prefix}{len(json_files)} JSON files, {len(images)} images: "
        f"{copied} copied, {unchanged} unchanged, {removed} removed"
    )
    if not args.dry_run and (copied or removed):
        print(f"Next: python3 {args.alfred_dir / 'scripts' / 'build_data.py'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
