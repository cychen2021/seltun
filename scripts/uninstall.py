#!/usr/bin/env -S uv run --script

# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Uninstall seltun, on Windows and on macOS. This script undoes `scripts/install.py`.

The script stops the daemon, removes autostart, and runs `uv tool uninstall seltun`. On macOS, sudo asks for the password to remove the launchd daemon and the sudoers rule. On Windows, the removal of the autostart task needs an elevated terminal.

Usage: uv run scripts/uninstall.py [--purge]
  --purge  Also remove the config file, the switch state and the log. On macOS, also remove the signing certificate from the login keychain.
Environment: SELTUN_CERT is the name of the certificate (default "seltun Code Signing").
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

CERT = os.environ.get("SELTUN_CERT", "seltun Code Signing")
KEYCHAIN = Path.home() / "Library" / "Keychains" / "login.keychain-db"


def run(*cmd: str | Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=check, text=True)


def output(*cmd: str) -> str | None:
    """The standard output of the command, or ``None`` if the command fails."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
    except OSError:
        return None
    return result.stdout if result.returncode == 0 else None


def data_dirs(seltun: str) -> list[Path]:
    """The directories of the config file, the switch state and the log. The script removes only directories with the name `seltun`."""
    shown = output(seltun, "paths") or ""
    dirs: list[Path] = []
    for line in shown.splitlines():
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        folder = Path(parts[1]).parent
        if folder.name == "seltun" and folder not in dirs:
            dirs.append(folder)
    return dirs


def main() -> None:
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(__doc__)
        return
    if args not in ([], ["--purge"]):
        sys.exit(f"Unknown arguments: {' '.join(args)}. See --help.")
    purge = bool(args)
    if sys.platform not in ("win32", "darwin"):
        sys.exit("seltun works on Windows and macOS only.")
    seltun = shutil.which("seltun")
    dirs: list[Path] = []
    if seltun is not None and output(seltun, "--version") is not None:
        # Get the locations before the uninstall removes the CLI.
        dirs = data_dirs(seltun) if purge else []
        run(seltun, "daemon", "stop", check=False)
        try:
            status = json.loads(output(seltun, "status", "--json") or "{}")
        except ValueError:
            status = {}
        if status.get("autostart") is not None:
            # On macOS, this step also stops a daemon that did not stop before.
            run(seltun, "autostart", "disable")
    else:
        print(
            "The seltun command is not on PATH. The script does not stop the daemon or remove autostart."
        )
    tools = output("uv", "tool", "list") or ""
    if any(line.split()[:1] == ["seltun"] for line in tools.splitlines()):
        run("uv", "tool", "uninstall", "seltun")
    else:
        print("uv has no tool with the name seltun.")
    if not purge:
        return
    for folder in dirs:
        print(f"Remove {folder}", flush=True)
        shutil.rmtree(folder, ignore_errors=True)
    if sys.platform == "darwin":
        found = subprocess.run(
            ["security", "find-certificate", "-c", CERT, str(KEYCHAIN)],
            capture_output=True,
        )
        if found.returncode == 0:
            # This command removes the certificate and its private key.
            run("security", "delete-identity", "-c", CERT, KEYCHAIN)


if __name__ == "__main__":
    main()
