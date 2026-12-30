#!/bin/sh
# Operational health check for a Specima installation.
#
# This is the single health surface the laboratory's operators and the container
# runtime share: it runs `specima doctor`, which reports whether the database
# directory is writable, the database file exists, the schema is current and the
# file passes SQLite's integrity check. The script adds the two things a
# supervisor needs on top of the command: a hard timeout so a wedged database
# cannot hang the probe, and the standard exit-code contract.
#
#   0  healthy
#   1  unhealthy (doctor found a failed check, or the probe timed out)
#   2  the probe could not run at all
#
# Usage: scripts/healthcheck.sh [--timeout SECONDS]
set -eu

timeout_seconds=20
while [ "$#" -gt 0 ]; do
    case "$1" in
        --timeout)
            [ "$#" -ge 2 ] || { echo "healthcheck: --timeout needs a value" >&2; exit 2; }
            timeout_seconds=$2
            shift 2
            ;;
        -h|--help)
            echo "usage: healthcheck.sh [--timeout SECONDS]"
            exit 0
            ;;
        *)
            echo "healthcheck: unknown argument: $1" >&2
            exit 2
            ;;
    esac
done

if ! command -v specima >/dev/null 2>&1; then
    echo "healthcheck: the specima command is not on PATH" >&2
    exit 2
fi

if command -v timeout >/dev/null 2>&1; then
    set +e
    timeout "$timeout_seconds" specima doctor --json >/dev/null
    status=$?
    set -e
    if [ "$status" -eq 124 ]; then
        echo "healthcheck: doctor timed out after ${timeout_seconds}s" >&2
        exit 1
    fi
else
    set +e
    specima doctor --json >/dev/null
    status=$?
    set -e
fi

case "$status" in
    0) exit 0 ;;
    1) echo "healthcheck: doctor reported an unhealthy installation" >&2; exit 1 ;;
    *) echo "healthcheck: doctor failed to run (exit ${status})" >&2; exit 2 ;;
esac
