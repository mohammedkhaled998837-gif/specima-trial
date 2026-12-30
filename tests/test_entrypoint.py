"""The real entry point: a subprocess, not a function call.

Every other test drives the CLI through ``CliRunner``, which calls ``main`` with
an argv it built itself. That misses what a user actually runs: the console
script and ``python -m``, which set the program name, load the module as
``__main__`` and configure logging before click sees anything. A command can work
under ``CliRunner`` and still be broken from a shell.

These tests run the module the way a person does and check the result that comes
back: the exit status, the database on disk, and the JSON on stdout.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from click.testing import CliRunner

from specima.cli.main import main

ROOT = Path(__file__).resolve().parent.parent


def _run_module(
    *args: str, module: str = "specima.cli.main", cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    source = str(ROOT / "src")
    environment["PYTHONPATH"] = (
        source
        if not environment.get("PYTHONPATH")
        else f"{source}{os.pathsep}{environment['PYTHONPATH']}"
    )
    return subprocess.run(
        [sys.executable, "-m", module, *args],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
        cwd=str(cwd) if cwd is not None else None,
    )


def test_the_entry_point_initialises_a_database(tmp_path: Path) -> None:
    database = tmp_path / "lab.db"
    completed = _run_module("--db", str(database), "db", "init")
    assert completed.returncode == 0, completed.stderr
    assert database.exists()
    assert "applied" in completed.stdout


def test_the_entry_point_answers_in_json(tmp_path: Path) -> None:
    database = tmp_path / "lab.db"
    assert _run_module("--db", str(database), "db", "init").returncode == 0
    completed = _run_module("--db", str(database), "--json", "quote", "list")
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == []


def test_the_entry_point_reports_a_refusal_with_a_non_zero_status(tmp_path: Path) -> None:
    database = tmp_path / "lab.db"
    assert _run_module("--db", str(database), "db", "init").returncode == 0
    completed = _run_module("--db", str(database), "quote", "show", "qte_not_a_real_id")
    assert completed.returncode != 0
    assert completed.stderr.strip()
    assert completed.stdout.strip() == ""


def test_the_entry_point_writes_a_database_where_it_was_told(tmp_path: Path) -> None:
    elsewhere = tmp_path / "nested"
    elsewhere.mkdir()
    database = elsewhere / "lab.db"
    assert _run_module("--db", str(database), "db", "init", cwd=tmp_path).returncode == 0
    assert database.exists()
    assert not (tmp_path / "lab.db").exists()


def test_the_entry_point_names_the_command_it_logged(tmp_path: Path) -> None:
    """A log record that says the command was ``none`` attributes nothing.

    The failure this guards: when a test calls ``main(argv)`` directly, click has
    no program name to build a command path from, so every record reads
    ``"command": "none"``. Under the real entry point the path is there, and this
    test reads it from the record a person would find in their logs.
    """
    database = tmp_path / "lab.db"
    assert _run_module("--db", str(database), "db", "init").returncode == 0
    completed = _run_module(
        "--db", str(database), "--verbose", "quote", "show", "qte_not_a_real_id"
    )
    assert completed.returncode != 0
    records = [
        json.loads(line)
        for line in completed.stderr.splitlines()
        if line.startswith("{") and '"command"' in line
    ]
    assert records, completed.stderr
    names = {str(record["command"]) for record in records}
    assert names == {"quote show"}, names


def test_the_logged_command_name_does_not_depend_on_how_it_was_started(tmp_path: Path) -> None:
    """The same command must log the same name from the shell and from the runner.

    This is the difference the entry-point tests exist to catch: a name that
    changes with the launcher cannot be counted, grouped or alerted on.
    """
    database = tmp_path / "lab.db"
    assert _run_module("--db", str(database), "db", "init").returncode == 0
    completed = _run_module(
        "--db", str(database), "--verbose", "quote", "show", "qte_not_a_real_id"
    )
    from_subprocess = _logged_names(completed.stderr)

    result = CliRunner().invoke(
        main, ["--db", str(database), "--verbose", "quote", "show", "qte_not_a_real_id"]
    )
    assert result.exit_code != 0
    from_runner = _logged_names(result.output)

    assert from_runner == from_subprocess == {"quote show"}, (from_runner, from_subprocess)


def _logged_names(stream: str) -> set[str]:
    """The command names in the structured log lines of one run."""
    return {
        str(json.loads(line)["command"])
        for line in stream.splitlines()
        if line.startswith("{") and '"command"' in line
    }


def test_python_dash_m_runs_the_package_and_keeps_the_exit_status(tmp_path: Path) -> None:
    """`python -m specima` must exist and must not swallow a refusal.

    The failure this guards: a `__main__` that calls the command and drops its
    return value exits 0 for every failure, so a CI step or a shell script that
    only reads `$?` sees success on work that was refused.
    """
    database = tmp_path / "lab.db"
    helped = _run_module("--help", module="specima")
    assert helped.returncode == 0, helped.stderr
    assert "invoice" in helped.stdout

    assert _run_module("--db", str(database), "db", "init", module="specima").returncode == 0
    refused = _run_module("--db", str(database), "quote", "show", "qte_nope", module="specima")
    assert refused.returncode == 2, (refused.returncode, refused.stderr)
    assert refused.stderr.strip()


def test_the_console_script_keeps_the_exit_status(tmp_path: Path) -> None:
    """The script setuptools generates for `[project.scripts]` must exit correctly.

    The generated script is three lines: import the command, call it, exit with
    what it returns. This writes that script by hand because the package is not
    installed in the test environment, and runs it the way a shell would.
    """
    script = tmp_path / "specima"
    script.write_text(
        "import sys\n"
        "from specima.cli.main import main\n"
        "if __name__ == '__main__':\n"
        "    sys.exit(main())\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    database = tmp_path / "lab.db"
    environment = dict(os.environ)
    source = str(ROOT / "src")
    environment["PYTHONPATH"] = (
        source
        if not environment.get("PYTHONPATH")
        else f"{source}{os.pathsep}{environment['PYTHONPATH']}"
    )

    healthy = subprocess.run(
        [sys.executable, str(script), "--db", str(database), "db", "init"],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    assert healthy.returncode == 0, healthy.stderr

    refused = subprocess.run(
        [sys.executable, str(script), "--db", str(database), "quote", "show", "qte_nope"],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    assert refused.returncode == 2, (refused.returncode, refused.stderr)
    assert refused.stdout.strip() == ""
