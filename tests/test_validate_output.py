import json

import pytest
import validate_output


@pytest.fixture
def output(tmp_path, monkeypatch):
    """A small valid output: a dict of datasets to change, and a function that writes it and
    returns the problems."""
    monkeypatch.setattr(validate_output, "MIN_COUNTS", dict.fromkeys(validate_output.MIN_COUNTS, 1))
    (tmp_path / "a.png").touch()
    datasets = {key: [{"name": key, "imageFile": "a.png"}] for key in validate_output.MIN_COUNTS}
    datasets["creatures"] = [{"name": "Centaur", "attack": 0, "growthMax": None}]
    datasets["warMachines"] = [{"name": "Ballista"}]
    datasets["secondarySkills"] = [{"name": "Wisdom", "levels": [{"imageFile": "a.png"}]}]
    datasets["spells"] = [{"name": "Bless"}, {"name": "Summon Boat"}]
    datasets["externalDwellings"] = [{"name": "Stables", "units": [{"name": "Centaur"}]}]
    datasets["heroes"] = [
        {
            "name": "Gem",
            "skills": [{"name": "Wisdom"}],
            "spells": ["Summon Boat or Bless (on maps with no water)"],
            "starterArmy": ["12–24 Centaur", "1 Ballista (50%)"],
        }
    ]

    def validate() -> list[str]:
        for key, items in datasets.items():
            data = {key: {"count": len(items), "items": items}}
            (tmp_path / f"{key}.json").write_text(json.dumps(data), encoding="utf-8")
        return validate_output.validate(tmp_path)

    return datasets, validate


def test_valid(output):
    _, validate = output
    assert validate() == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda d: d["spells"][0].update(name=""), ": no name"),
        (lambda d: d["artifacts"].clear(), "artifacts: 0 items, expected at least 1"),
        (
            lambda d: d["artifacts"].append(d["artifacts"][0]),
            "artifacts: artifacts: listed 2 times",
        ),
        (
            lambda d: d["secondarySkills"][0]["levels"][0].update(imageFile="b.png"),
            "secondarySkills: Wisdom: image not found: b.png",
        ),
        (
            lambda d: d["externalDwellings"][0]["units"][0].update(name="Elf"),
            "externalDwellings: Stables: Elf is not in creatures",
        ),
        (
            lambda d: d["heroes"][0]["starterArmy"].append("2-4 Centaur"),
            "heroes: Gem: 2-4 Centaur is not in creatures or warMachines",
        ),
        (lambda d: d["spells"].pop(), "heroes: Gem: Summon Boat is not in spells"),
    ],
)
def test_problem(output, change, problem):
    datasets, validate = output
    change(datasets)
    assert any(found.endswith(problem) for found in validate())


def test_missing_file(tmp_path, capsys):
    assert validate_output.main(["--output-dir", str(tmp_path)]) == 1
    assert "heroes: could not read" in capsys.readouterr().err
