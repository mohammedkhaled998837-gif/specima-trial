"""``python -m specima``: the package as a command.

The console script and this module must behave the same, including the exit
status: a script that runs a command and checks only the shell's status must not
see success when the command refused. ``run_cli`` returns the status, so it is
raised as ``SystemExit`` rather than dropped on the floor.
"""

from specima.cli.main import run_cli

if __name__ == "__main__":
    raise SystemExit(run_cli())
