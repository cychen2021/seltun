"""Find and start ``seltund``, the Rust daemon (``docs/daemon.md``).

The wheel has the binary in ``seltun/bin/`` (``hatch_build.py``), and on Windows also ``wintun.dll``. In a source checkout, the fallback is ``native/target/release/``. The CLI gives the daemon absolute ``--config`` and ``--state`` paths. Thus the daemon does not depend on ``PATH`` or on the working directory.

The name of the executable is important: the upstream proxy sees each forwarded connection as a connection of the process ``seltund.exe`` (``seltund`` on macOS).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .control import request
from .support.errors import DaemonNotRunning, SeltunError

__all__ = [
    "DAEMON_EXE",
    "command",
    "find_binary",
    "run",
    "start_background",
    "wait_for_exit",
]

DAEMON_EXE = "seltund.exe" if sys.platform == "win32" else "seltund"

_PACKAGE = Path(__file__).resolve().parent
_CHECKOUT_BUILD = _PACKAGE.parents[1] / "native" / "target" / "release" / DAEMON_EXE


def find_binary() -> Path:
    for candidate in (_PACKAGE / "bin" / DAEMON_EXE, _CHECKOUT_BUILD):
        if candidate.is_file():
            return candidate
    if found := shutil.which(DAEMON_EXE):
        return Path(found)
    raise SeltunError(
        f"{DAEMON_EXE} is not found. Install with `uv tool install`. In a checkout, run `cargo build --release --manifest-path native/Cargo.toml`."
    )


def command(config: Path, state: Path, log: Path | None) -> list[str]:
    """The command line of the daemon for the given config file and state file. If ``log`` is set, the daemon adds its log to that file."""
    argv = [
        str(find_binary()),
        "--config",
        str(config.resolve()),
        "--state",
        str(state.resolve()),
    ]
    if log is not None:
        argv += ["--log-file", str(log)]
    return argv


def wait_for_exit(pid: int, timeout: float) -> bool:
    """Wait until the process ``pid`` stops. Return false if it continues to run after ``timeout`` seconds.

    The daemon closes its control port before it removes the adapter. Thus a port that does not answer does not show that the process stopped. The elevated daemon also has a different owner (root on macOS), but these checks need no special rights.
    """
    if sys.platform == "win32":
        return _wait_for_exit_windows(pid, timeout)
    deadline = time.monotonic() + timeout
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            pass
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)


def _wait_for_exit_windows(pid: int, timeout: float) -> bool:
    import ctypes
    from ctypes import wintypes

    synchronize, wait_timeout = 0x00100000, 0x00000102
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.OpenProcess(synchronize, False, pid)
    if not handle:
        # The process does not exist (any more).
        return True
    try:
        return kernel32.WaitForSingleObject(handle, int(timeout * 1000)) != wait_timeout
    finally:
        kernel32.CloseHandle(handle)


def run(argv: list[str]) -> int:
    """Run the daemon in the foreground until it stops. Ctrl+C also reaches the daemon. Thus the code waits for the daemon to remove the adapter.

    On macOS, the daemon must run as root. If this process is not root, ``sudo`` starts the daemon and asks for the password if it must. The command line has absolute paths, so the files of the user stay the same.
    """
    if sys.platform == "darwin" and os.geteuid() != 0:
        argv = ["sudo", *argv]
    process = subprocess.Popen(argv)
    try:
        return process.wait()
    except KeyboardInterrupt:
        try:
            return process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            return process.wait()


def start_background(argv: list[str], control: tuple[str, int], log: Path) -> int:
    """Start the daemon in a separate process and return its pid when its control port answers.

    The daemon gets its own process group. Thus the daemon continues when you close the terminal. On Windows, the daemon also leaves the job of this process, if the job permits it.

    The daemon must have administrator rights (root on macOS) to create the TUN adapter. Without them, the daemon runs but cannot turn on. ``seltun status`` shows the reason. ``seltun autostart enable`` installs the way to start the daemon with these rights: a scheduled task on Windows, a launchd daemon on macOS.
    """
    log.parent.mkdir(parents=True, exist_ok=True)
    options: dict = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            process = subprocess.Popen(
                argv,
                creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB,
                **options,
            )
        except PermissionError:
            process = subprocess.Popen(argv, creationflags=flags, **options)
    else:
        process = subprocess.Popen(argv, start_new_session=True, **options)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if (code := process.poll()) is not None:
            raise SeltunError(
                f"The daemon stopped immediately (code {code}). Run `seltun daemon run` to see the reason, or read {log}."
            )
        try:
            request(control, "ping", timeout=1)
            return process.pid
        except DaemonNotRunning:
            time.sleep(0.2)
    raise SeltunError(
        f"The daemon (pid {process.pid}) does not answer on {control[0]}:{control[1]} after 10 seconds. See {log}."
    )
