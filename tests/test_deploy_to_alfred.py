import json
from pathlib import Path

import deploy_to_alfred
import pytest
import validate_output


@pytest.fixture
def deploy(tmp_path, monkeypatch):
    """Return a function that writes a creatures dataset of a number of items to output/, deploys
    it, and returns the exit code and the files then in the workflow. Three are expected."""
    output_dir = tmp_path / "output"
    data_dir = tmp_path / "alfred" / "workflow" / "data"
    (output_dir / "images" / "creatures").mkdir(parents=True)
    data_dir.mkdir(parents=True)
    monkeypatch.setattr(deploy_to_alfred, "OUTPUT_DIR", output_dir)
    monkeypatch.setitem(validate_output.MIN_COUNTS, "creatures", 3)

    def run(count: int, *args: str) -> tuple[int, set[str]]:
        items = [
            {"name": f"Creature {n}", "imageFile": f"images/creatures/{n}.png"}
            for n in range(count)
        ]
        for item in items:
            (output_dir / item["imageFile"]).touch()
        (output_dir / "creatures.json").write_text(
            json.dumps({"creatures": {"count": count, "items": items}}), encoding="utf-8"
        )
        code = deploy_to_alfred.main(["--alfred-dir", str(tmp_path / "alfred"), *args])
        return code, {file.name for file in Path(data_dir).rglob("*") if file.is_file()}

    return run


FULL = {"creatures.json", "0.png", "1.png", "2.png"}


def test_deploys_valid_data_without_the_other_datasets(deploy):
    assert deploy(3) == (0, FULL)


def test_incomplete_data_changes_nothing(deploy, capsys):
    deploy(3)
    assert deploy(1) == (1, FULL)
    assert "creatures: 1 items, expected at least 3" in capsys.readouterr().err


def test_force_deploys_incomplete_data(deploy):
    deploy(3)
    assert deploy(1, "--force") == (0, {"creatures.json", "0.png"})


def test_dry_run_changes_nothing(deploy):
    assert deploy(3, "--dry-run") == (0, set())


def test_missing_image_is_refused_even_with_force(deploy, tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "touch", lambda self: None)
    assert deploy(3, "--force") == (1, set())
