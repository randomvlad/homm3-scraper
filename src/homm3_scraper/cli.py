"""Scrape Heroes of Might and Magic III data from heroes.thelazy.net into JSON files, along
with the matching images."""

import argparse
import logging
from datetime import UTC, datetime
from pathlib import Path

from homm3_scraper import (
    scrape_adventure_map_objects,
    scrape_artifacts,
    scrape_creatures,
    scrape_external_dwellings,
    scrape_heroes,
    scrape_secondary_skills,
    scrape_spells,
    scrape_war_machines,
)
from homm3_scraper.wiki import (
    CACHE_DIR,
    OUTPUT_DIR,
    Dataset,
    WikiSession,
    configure_logging,
    summarize,
    write_output,
)

ALL = "all"
DATASETS = {
    dataset.name: dataset
    for dataset in (
        scrape_artifacts.DATASET,
        scrape_external_dwellings.DATASET,
        scrape_adventure_map_objects.DATASET,
        scrape_creatures.DATASET,
        scrape_secondary_skills.DATASET,
        scrape_spells.DATASET,
        scrape_war_machines.DATASET,
        scrape_heroes.DATASET,
    )
}

logger = logging.getLogger(__name__)


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="homm3-scraper", description=__doc__)
    parser.add_argument(
        "datasets",
        nargs="*",
        metavar="DATASET",
        help=f"datasets to scrape: {ALL} (default), {', '.join(DATASETS)}",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="maximum number of table rows to scrape and process per dataset (default: all)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=OUTPUT_DIR,
        help="folder to write the JSON files and images to (default: %(default)s)",
    )
    parser.add_argument(
        "--cache",
        action="store_true",
        help="read wiki pages saved by earlier runs with --cache, and save the others, in "
        f"{CACHE_DIR}; delete that folder to fetch new pages",
    )
    args = parser.parse_args(argv)

    unknown = [name for name in args.datasets if name != ALL and name not in DATASETS]
    if unknown:
        parser.error(
            f"unknown dataset {', '.join(unknown)} (choose from {ALL}, {', '.join(DATASETS)})"
        )
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")

    # In the order given, without duplicates; "all" or none at all means every dataset.
    if not args.datasets or ALL in args.datasets:
        args.datasets = list(DATASETS)
    args.datasets = [DATASETS[name] for name in dict.fromkeys(args.datasets)]
    return args


def run(dataset: Dataset, session, limit, output_dir: Path) -> str:
    """Scrape the dataset and write its JSON file. Return its summary line."""
    generated_on = datetime.now(UTC).isoformat(timespec="seconds")
    (output_dir / dataset.image_path).mkdir(parents=True, exist_ok=True)
    dataset.skipped.clear()
    items = dataset.scrape(session, output_dir, limit)
    write_output(dataset, items, generated_on, output_dir)
    return summarize(dataset, items, output_dir)


def main(argv=None) -> int:
    """Scrape the datasets named on the command line. Return the exit code: 1 if any
    dataset failed or had rows skipped, else 0."""
    args = parse_args(argv)
    configure_logging()

    summaries = []
    failed = []
    output_dir = args.output_dir.expanduser().resolve()
    session = WikiSession(CACHE_DIR if args.cache else None)
    for dataset in args.datasets:
        logger.info("Scraping %s", dataset.label)
        try:
            summaries.append(run(dataset, session, args.limit, output_dir))
        except Exception:
            logger.exception("Failed to scrape %s", dataset.label)
            failed.append(dataset.name)

    if session.cached_pages:
        logger.info("Read %d pages from the cache, %s", session.cached_pages, CACHE_DIR)
    for summary in summaries:
        logger.info(summary)
    incomplete = [
        dataset for dataset in args.datasets if dataset.skipped and dataset.name not in failed
    ]
    for dataset in incomplete:
        logger.error("Skipped rows of %s: %s", dataset.label, ", ".join(dataset.skipped))
    if failed:
        logger.error("Failed datasets: %s", ", ".join(failed))
    return 1 if failed or incomplete else 0
