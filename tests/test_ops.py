"""The health surface: one probe the container and the runbook share.

The container's HEALTHCHECK, the compose healthcheck and the operator runbook all
run `scripts/healthcheck.sh`, which wraps `specima doctor`. These tests keep the
three of them wired to the same script, and exercise the script's own contract
without needing a container.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "healthcheck.sh"
NEEDS_SH = pytest.mark.skipif(
    not Path("/bin/sh").exists(), reason="the probe is a shell script for the container"
)


def test_the_probe_is_executable_and_names_the_doctor_command() -> None:
    assert SCRIPT.is_file()
    assert os.access(SCRIPT, os.X_OK), "the container runs it directly, so it must be executable"
    assert "specima doctor" in SCRIPT.read_text(encoding="utf-8")


def test_the_dockerfile_runs_the_probe_as_its_healthcheck() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "HEALTHCHECK" in dockerfile
    assert "/app/scripts/healthcheck.sh" in dockerfile
    assert "COPY scripts ./scripts" in dockerfile, "the probe has to be inside the image"


def test_compose_runs_the_same_probe() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "/app/scripts/healthcheck.sh" in compose


def _run_probe(*arguments: str, path: str | None = None) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    if path is None:
        environment.pop("PATH", None)
    else:
        environment["PATH"] = path
    return subprocess.run(
        ["/bin/sh", str(SCRIPT), *arguments],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )


@NEEDS_SH
def test_the_probe_reports_that_it_cannot_find_the_command() -> None:
    result = _run_probe(path="/nonexistent")
    assert result.returncode == 2
    assert "not on PATH" in result.stderr


@NEEDS_SH
def test_the_probe_rejects_an_unknown_argument() -> None:
    result = _run_probe("--nonsense", path=os.environ.get("PATH", ""))
    assert result.returncode == 2
    assert "unknown argument" in result.stderr


@NEEDS_SH
def test_the_probe_requires_a_value_after_timeout() -> None:
    result = _run_probe("--timeout", path=os.environ.get("PATH", ""))
    assert result.returncode == 2
    assert "needs a value" in result.stderr


@NEEDS_SH
def test_the_probe_maps_a_failing_doctor_to_exit_one(tmp_path: Path) -> None:
    """A stub `specima` that fails stands in for an unhealthy installation."""
    stub = tmp_path / "specima"
    stub.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    stub.chmod(0o755)
    result = _run_probe(path=f"{tmp_path}:{os.environ.get('PATH', '')}")
    assert result.returncode == 1
    assert "unhealthy" in result.stderr


@NEEDS_SH
def test_the_probe_passes_a_healthy_installation(tmp_path: Path) -> None:
    stub = tmp_path / "specima"
    stub.write_text("#!/bin/sh\necho '{\"healthy\": true}'\n", encoding="utf-8")
    stub.chmod(0o755)
    result = _run_probe(path=f"{tmp_path}:{os.environ.get('PATH', '')}")
    assert result.returncode == 0


@NEEDS_SH
def test_the_probe_reports_a_command_that_cannot_run(tmp_path: Path) -> None:
    stub = tmp_path / "specima"
    stub.write_text("#!/bin/sh\nexit 4\n", encoding="utf-8")
    stub.chmod(0o755)
    result = _run_probe(path=f"{tmp_path}:{os.environ.get('PATH', '')}")
    assert result.returncode == 2
    assert "failed to run" in result.stderr


@NEEDS_SH
@pytest.mark.parametrize("argument", ["-h", "--help"])
def test_the_probe_documents_itself(argument: str) -> None:
    result = _run_probe(argument, path=os.environ.get("PATH", ""))
    assert result.returncode == 0
    assert "usage:" in result.stdout
