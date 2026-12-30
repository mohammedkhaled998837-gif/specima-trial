# Contributing

## Getting set up

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
pip install --no-deps -e .
pytest -q
```

## The checks a change has to pass

Two kinds of gate, each declared in one place only.

**Local gates** run on any machine with the repository checked out: no network, no
container. `scripts/release.py` runs them before it tags, and the CI workflow runs
the same list, so a tag cannot land while the push would be red.

| Gate | Command | Floor |
| --- | --- | --- |
| Tests | `pytest -q` | every test passes |
| Coverage | `pytest -q --cov=specima` | `fail_under` under `[tool.coverage.report]` in `pyproject.toml`, so both places read one number |
| Lint | `ruff check src tests` | clean |
| Formatting | `ruff format --check src tests` | clean |
| Types | `mypy --strict src tests` | clean |
| Security rules | `ruff check --select S src` | clean |
| Clean environment | `python scripts/venv_gate.py` | the package installs from nothing, with every extra it declares, and the suite passes there |
| Duplication | `python scripts/duplication.py src --block-ceiling 2 --sibling-ceiling 4` | repeated six-line blocks at or under 2% of all blocks, near-duplicate function pairs at or under 4% of all functions. The filtered-line percentage is printed for the release note and is not gated: a uniform command layer scores high on it without containing a copy |

**CI-only gates** need the network or a container, which the machine that tags a
release does not have. They block the push and not the tag, and they are not
`continue-on-error`: a failure is a result to fix.

| Gate | Command | Why it cannot run on the release machine |
| --- | --- | --- |
| Dependency audit (`pip-audit`) | `uv run python scripts/audit_runtime.py` | queries the advisory database over the network, and it audits the runtime set only, because a CVE in a development tool is not a CVE in the package |
| Wheel smoke test | build the wheel, install it, run `specima --version` and `db init` | needs a clean install environment |

**The gates are recorded, and a tag is a claim about one commit.** The suite runs in
shards (four calls over the test files, with coverage appended across them and the
floor read once from `pyproject.toml`), so no single call carries the whole run, and
each gate's answer is written to `.git/specima-gates.json` with the commit it ran on:

```bash
python scripts/release.py --version 1.2.0 --gates-only   # run the gates, record them
python scripts/release.py --version 1.2.0 --reuse-gates  # tag on that record
```

`--reuse-gates` refuses a record that is for another commit, that lists a different
set of gates, that was edited after it was written, that contains a failing gate, or
that is more than thirty minutes old. Nothing is skipped: the same tests, the same
linters and the same coverage floor, only in parts.

**One recorded exception.** The duplication report is `continue-on-error: true`
because this tree is over its ceiling by a recorded decision (the changelog says
why and by how much); it reports and does not block. Any other non-blocking step
fails `tests/test_release_script.py`, which also checks that every local gate is
in both places and every CI-only gate is in neither.

## Updating a dependency

The runtime set is four packages: `click`, `sentry-sdk`, `structlog` and
`typing-extensions`. They are pinned or ranged in `[project] dependencies` and
locked in `uv.lock`.

1. Any contributor may open the bump; there is no separate owner to wait for. Do it
   when `pip-audit` reports a finding in one of them, and once a month whether it
   reports or not.
2. `uv lock --upgrade-package <name>`, then run the local gates above and
   `uv run python scripts/audit_runtime.py`. A finding in the runtime set is fixed by
   the upgrade or skipped with the reason written beside it - never by widening the
   audit.
3. A finding in a development tool is not a finding in the package. Record it by
   name, CVE and reason in `SECURITY.md` and leave the audit scoped to the runtime
   set.
4. The changelog records the version that moved and why.

## How the code is organised

* `specima/domain/` holds rules that are true regardless of storage: measured
  values, quality control, intake acceptance, pricing, state machines. It does
  not import the store and does not read the clock directly.
* `specima/store/` holds SQLite access: the connection, migrations, one
  repository per aggregate, and the audit log.
* `specima/cli/` parses arguments, calls one repository or domain function
  inside one transaction, and formats the answer.

A change that needs to compute something in a renderer belongs in the domain
instead. A change that needs a query inside a loop belongs in one query.

## Adding a schema change

Migrations are append-only. Add the next number under
`src/specima/store/sql/`, never edit a released file, and add the column or table
to the repository that owns it in the same change.

## Commit messages

Conventional commits: `feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`,
`build:`, `ci:`. One self-contained change per commit, tests green.
