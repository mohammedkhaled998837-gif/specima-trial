"""The duplication tool measures what it says it measures, and skips safely.

The tool is a script rather than part of the package, so it is imported from its
path. What matters here is that its shortcut never changes the answer: a pair the
length check drops must be a pair the matcher would have dropped too.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("duplication", ROOT / "scripts" / "duplication.py")
assert SPEC is not None
assert SPEC.loader is not None
duplication = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(duplication)


def test_a_pair_too_far_apart_in_length_is_skipped() -> None:
    """A ten-line body and a hundred-line body cannot be a near duplicate."""
    assert duplication.cannot_reach("x" * 100, "y" * 1000, 0.8) is True


def test_a_pair_of_the_same_length_is_measured() -> None:
    assert duplication.cannot_reach("x" * 100, "y" * 100, 0.8) is False


def test_an_empty_body_is_skipped() -> None:
    assert duplication.cannot_reach("", "x" * 100, 0.8) is True


def test_the_shortcut_agrees_with_the_matcher() -> None:
    """Whatever the shortcut drops, the matcher would not have reported."""
    bodies = [
        "a = 1\nb = 2\nreturn a + b",
        "a = 1\nb = 2\nreturn a + b\n",
        "x = compute()\nfor row in rows:\n    x += row\nreturn x",
        "return None",
        "value = load(path)\nif value is None:\n    raise Missing(path)\nreturn value",
    ]
    for left in bodies:
        for right in bodies:
            skipped = duplication.cannot_reach(left, right, 0.8)
            matched = duplication.SequenceMatcher(None, left, right).ratio() >= 0.8
            assert not (skipped and matched), (left, right)


def _tree(directory: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return directory


COPY = """def first(values):
    total = 0
    for value in values:
        total += value
    return total


def second(values):
    total = 0
    for value in values:
        total += value
    return total
"""


def test_the_report_is_written_beside_the_tree_it_measured(tmp_path: Path) -> None:
    tree = _tree(tmp_path / "tree", {"one.py": COPY})
    report = tmp_path / "report.json"
    assert duplication.main([str(tree), "--report", str(report)]) == 0
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["algorithm"] == duplication.ALGORITHM
    assert payload["digest"]
    assert payload["line_percent"] > 0
    assert payload["blocks"] > 0


def test_an_unchanged_tree_answers_from_the_report(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    tree = _tree(tmp_path / "tree", {"one.py": COPY})
    report = tmp_path / "report.json"
    assert duplication.main([str(tree), "--report", str(report)]) == 0
    first = capsys.readouterr().out
    assert "measured earlier" not in first
    assert duplication.main([str(tree), "--report", str(report)]) == 0
    second = capsys.readouterr().out
    assert "measured earlier on this tree" in second
    # everything after the first line is the same measurement, minus the note
    assert second.splitlines()[1:] == first.splitlines()[1:]


def test_one_edited_line_measures_again(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    tree = _tree(tmp_path / "tree", {"one.py": COPY})
    report = tmp_path / "report.json"
    assert duplication.main([str(tree), "--report", str(report)]) == 0
    capsys.readouterr()
    _tree(tree, {"one.py": COPY + "\n\ndef third(values):\n    return len(values)\n"})
    assert duplication.main([str(tree), "--report", str(report)]) == 0
    assert "measured earlier" not in capsys.readouterr().out


def test_no_cache_measures_again(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    tree = _tree(tmp_path / "tree", {"one.py": COPY})
    report = tmp_path / "report.json"
    assert duplication.main([str(tree), "--report", str(report)]) == 0
    capsys.readouterr()
    assert duplication.main([str(tree), "--report", str(report), "--no-cache"]) == 0
    assert "measured earlier" not in capsys.readouterr().out


def test_a_report_from_another_algorithm_is_not_reused(tmp_path: Path) -> None:
    tree = _tree(tmp_path / "tree", {"one.py": COPY})
    report = tmp_path / "report.json"
    assert duplication.main([str(tree), "--report", str(report)]) == 0
    payload = json.loads(report.read_text(encoding="utf-8"))
    payload["algorithm"] = duplication.ALGORITHM - 1
    report.write_text(json.dumps(payload), encoding="utf-8")
    assert duplication.main([str(tree), "--report", str(report)]) == 0
    assert json.loads(report.read_text(encoding="utf-8"))["algorithm"] == duplication.ALGORITHM


def test_a_ceiling_over_the_measure_fails_the_run(tmp_path: Path) -> None:
    tree = _tree(tmp_path / "tree", {"one.py": COPY})
    report = tmp_path / "report.json"
    assert duplication.main([str(tree), "--report", str(report), "--ceiling", "0.1"]) == 1
    assert duplication.main([str(tree), "--report", str(report), "--ceiling", "99"]) == 0


def test_the_json_record_is_the_stored_record(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    tree = _tree(tmp_path / "tree", {"one.py": COPY})
    report = tmp_path / "report.json"
    assert duplication.main([str(tree), "--report", str(report), "--json"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed == json.loads(report.read_text(encoding="utf-8"))


def test_the_sibling_ceiling_fails_the_run(tmp_path: Path) -> None:
    tree = _tree(tmp_path / "tree", {"one.py": COPY})
    report = tmp_path / "report.json"
    assert duplication.main([str(tree), "--report", str(report), "--sibling-ceiling", "0.1"]) == 1
    assert duplication.main([str(tree), "--report", str(report), "--sibling-ceiling", "99"]) == 0
