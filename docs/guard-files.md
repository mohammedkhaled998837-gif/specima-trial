# Guard files

A guard file is a document someone relies on to recover: the runbook when a run
fails, the command reference when a flag is forgotten, the README when the project
is handed over, the changelog when a release is questioned. Each one is checked by
`tests/test_documents.py`, which fails when the file is missing or loses a section
it must keep.

| File | Guarded by | What must survive |
| --- | --- | --- |
| `README.md` | `tests/test_documents.py` | install, quick start, exit codes, error tracking, monitoring, configuration, troubleshooting, where things live |
| `docs/command-reference.md` | `tests/test_documents.py` and `tests/test_cli_surface.py` | every command's entry, and parity with the parser in both directions |
| `docs/runbook.md` | `tests/test_documents.py` | its sections |
| `docs/architecture.md` | `tests/test_documents.py` | the one-home-per-rule statements and the deliberate limits |
| `docs/releases.md` | `tests/test_documents.py` and `tests/test_release_script.py` | how a tag is created, what is measured, the measurement log |
| `docs/security.md` | `tests/test_documents.py` | its sections |
| `SECURITY.md` | `tests/test_documents.py` and `tests/test_audit_runtime.py` | its sections, and the development-only advisory recorded with its CVE |
| `CONTRIBUTING.md` | `tests/test_documents.py` and `tests/test_release_script.py` | its sections, and the two classes of gate with the CI-only ones named |
| `CHANGELOG.md` | `tests/test_documents.py` and `tests/test_version.py` | the unreleased heading and the released ones |

The suite is additive: a test case may be rewritten, a test file may not be
deleted or replaced. `tests/test_documents.py` holds the list of test files and
fails if one disappears, and the changelog records any move of cases between
files.
