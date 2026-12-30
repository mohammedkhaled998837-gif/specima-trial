#!/usr/bin/env python3
"""Measure duplication in a Python tree.

Three numbers, because they fail in different ways:

* exact duplicate non-blank, non-comment lines, as a percentage of all such lines;
* repeated six-line blocks (a copy-paste of a whole function body);
* near-duplicate function pairs at or above a similarity ratio.

The CI gate is the block number: a repeated six-line block is a copy, while a
single repeated line is usually a dictionary key, a SQL column list or an
``__init__`` assignment that belongs in both places. The exact-line percentage
is still reported and gated, at a loose ceiling, because a jump in it is worth
looking at even when it is not a copy.

Usage: python scripts/duplication.py src [--ceiling 2.0] [--threshold 0.8]
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

BLOCK = 6
# Bumped when a measure changes meaning: a stored number from an older measure is
# not comparable with a new one, so the report is thrown away instead of reused.
ALGORITHM = 1
REPORT = Path(".git") / "duplication-report.json"


def docstring_lines(tree: ast.AST) -> set[int]:
    """The line numbers a docstring occupies, which are prose rather than code."""
    lines: set[int] = set()
    holders = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    for node in ast.walk(tree):
        if not isinstance(node, holders):
            continue
        body = getattr(node, "body", [])
        if not body or not isinstance(body[0], ast.Expr):
            continue
        value = body[0].value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            end = body[0].end_lineno
            if end is not None:
                lines.update(range(body[0].lineno, end + 1))
    return lines


def code_lines(path: Path) -> list[str]:
    """Non-blank lines with comments and docstrings removed."""
    source = path.read_text(encoding="utf-8")
    prose = docstring_lines(ast.parse(source))
    lines = []
    for number, line in enumerate(source.splitlines(), start=1):
        if number in prose:
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        lines.append(stripped)
    return lines


def significant(line: str) -> bool:
    """Lines long enough for a repeat to mean something.

    ``return None`` and a bare ``)`` appear in every module; counting them as
    duplication would make the number meaningless and hide the copies that
    matter.
    """
    return len(line.split()) >= 4 or len(line) >= 24


def exact_ratio(files: dict[Path, list[str]]) -> tuple[float, int, int]:
    counts: Counter[str] = Counter()
    for lines in files.values():
        counts.update(line for line in lines if significant(line))
    total = sum(counts.values())
    duplicated = sum(count - 1 for count in counts.values() if count > 1)
    return (100.0 * duplicated / total if total else 0.0), duplicated, total


def block_ratio(files: dict[Path, list[str]]) -> tuple[float, int, int]:
    """Share of six-line blocks that appear more than once."""
    blocks: Counter[tuple[str, ...]] = Counter()
    for lines in files.values():
        for start in range(0, max(0, len(lines) - BLOCK + 1)):
            blocks[tuple(lines[start : start + BLOCK])] += 1
    total = sum(blocks.values())
    duplicated = sum(count for count in blocks.values() if count > 1)
    return (100.0 * duplicated / total if total else 0.0), duplicated, total


def repeated_blocks(files: dict[Path, list[str]]) -> int:
    blocks: Counter[tuple[str, ...]] = Counter()
    for lines in files.values():
        for start in range(0, max(0, len(lines) - BLOCK + 1)):
            blocks[tuple(lines[start : start + BLOCK])] += 1
    return sum(1 for count in blocks.values() if count > 1)


def functions(path: Path) -> list[tuple[str, str]]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = ast.get_source_segment(source, node) or ""
            normalised = "\n".join(line.strip() for line in body.splitlines() if line.strip())
            found.append((f"{path}:{node.lineno}:{node.name}", normalised))
    return found


def cannot_reach(left: str, right: str, threshold: float) -> bool:
    """Whether two function bodies are too different in length to reach the threshold.

    ``SequenceMatcher`` can match at most the shorter of the two strings, so the
    ratio can never exceed ``2 * min / (len(left) + len(right))``. Comparing that
    bound is a length check; running the matcher to find out the same thing is what
    made a full run take a minute.
    """
    if not left or not right:
        return True
    return 2.0 * min(len(left), len(right)) / (len(left) + len(right)) < threshold


def near_duplicates(files: dict[Path, list[str]], threshold: float) -> list[tuple[str, str, float]]:
    corpus = [pair for path in files for pair in functions(path)]
    pairs = []
    for index, (left_name, left) in enumerate(corpus):
        for right_name, right in corpus[index + 1 :]:
            if left_name == right_name or cannot_reach(left, right, threshold):
                continue
            ratio = SequenceMatcher(None, left, right).ratio()
            if ratio >= threshold:
                pairs.append((left_name, right_name, round(ratio, 3)))
    return pairs


def tree_digest(paths: list[Path]) -> str:
    """A fingerprint of the tree the numbers were measured on.

    Names and contents, in sorted order, so an unchanged tree hashes the same on
    any machine and a single edited line hashes differently.
    """
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(str(path).encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def stored_report(path: Path) -> dict[str, Any] | None:
    """The last report, or ``None`` when there is none to read."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def measure(paths: list[Path], threshold: float) -> dict[str, Any]:
    """Every number the tool reports, as one record."""
    files = {path: code_lines(path) for path in paths}
    percentage, duplicated, total = exact_ratio(files)
    blocks_percentage, duplicated_blocks, total_blocks = block_ratio(files)
    pairs = near_duplicates(files, threshold)
    corpus = [pair for path in paths for pair in functions(path)]
    command_functions = [pair for path in paths if "cli" in path.parts for pair in functions(path)]
    command_pairs = [pair for pair in pairs if "/cli/" in pair[0] and "/cli/" in pair[1]]
    return {
        "algorithm": ALGORITHM,
        "files": len(paths),
        "lines": total,
        "duplicated_lines": duplicated,
        "line_percent": round(percentage, 2),
        "blocks": total_blocks,
        "duplicated_blocks": duplicated_blocks,
        "block_percent": round(blocks_percentage, 2),
        "functions": len(corpus),
        "near_duplicate_pairs": len(pairs),
        "command_functions": len(command_functions),
        "command_pairs": len(command_pairs),
        "command_percent": round(
            100.0 * len(command_pairs) / len(command_functions) if command_functions else 0.0, 2
        ),
        "sibling_percent": round(100.0 * len(pairs) / len(corpus) if corpus else 0.0, 2),
        "threshold": threshold,
        "pairs": [
            {"left": left, "right": right, "ratio": ratio} for left, right, ratio in pairs[:10]
        ],
    }


def print_report(report: dict[str, Any], reused: bool) -> None:
    note = " (measured earlier on this tree)" if reused else ""
    print(f"files: {report['files']}{note}")
    print(
        f"exact duplicate significant lines: {report['duplicated_lines']} of {report['lines']} "
        f"({report['line_percent']:.2f}%)"
    )
    print(
        f"repeated {BLOCK}-line blocks: {report['duplicated_blocks']} of {report['blocks']} "
        f"({report['block_percent']:.2f}%)"
    )
    print(
        f"near-duplicate function pairs >= {report['threshold']}: {report['near_duplicate_pairs']}"
    )
    for pair in report["pairs"]:
        print(f"  {pair['ratio']}  {pair['left']}  ~  {pair['right']}")
    print(
        "structural: "
        f"command-body similarity {report['command_percent']:.2f}% ; "
        f"sibling-function similarity {report['sibling_percent']:.2f}%"
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Measure duplication in Python source.")
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--ceiling", type=float, default=None, help="Fail above this exact-line percentage."
    )
    parser.add_argument(
        "--block-ceiling", type=float, default=None, help="Fail above this block percentage."
    )
    parser.add_argument(
        "--sibling-ceiling",
        type=float,
        default=None,
        help="Fail above this sibling-function similarity percentage.",
    )
    parser.add_argument("--threshold", type=float, default=0.8)
    parser.add_argument(
        "--report",
        type=Path,
        default=REPORT,
        help="Where the last measurement is kept, keyed to the tree it measured.",
    )
    parser.add_argument(
        "--no-cache", action="store_true", help="Measure again even if the tree is unchanged."
    )
    parser.add_argument("--json", action="store_true", help="Print the record as JSON.")
    arguments = parser.parse_args(argv)

    paths = sorted(arguments.root.rglob("*.py"))
    digest = tree_digest(paths)
    stored = stored_report(arguments.report)
    reused = (
        not arguments.no_cache
        and stored is not None
        and stored.get("digest") == digest
        and stored.get("algorithm") == ALGORITHM
    )
    if reused and stored is not None:
        report = stored
    else:
        report = measure(paths, arguments.threshold)
        report["digest"] = digest
        arguments.report.parent.mkdir(parents=True, exist_ok=True)
        arguments.report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", "utf-8")

    if arguments.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print_report(report, reused)

    failed = False
    if arguments.ceiling is not None and report["line_percent"] > arguments.ceiling:
        print(f"duplication gate failed: {report['line_percent']:.2f}% > {arguments.ceiling}%")
        failed = True
    if (
        arguments.sibling_ceiling is not None
        and report["sibling_percent"] > arguments.sibling_ceiling
    ):
        print(
            f"sibling duplication gate failed: "
            f"{report['sibling_percent']:.2f}% > {arguments.sibling_ceiling}%"
        )
        failed = True
    if arguments.block_ceiling is not None and report["block_percent"] > arguments.block_ceiling:
        print(
            f"block duplication gate failed: "
            f"{report['block_percent']:.2f}% > {arguments.block_ceiling}%"
        )
        failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
