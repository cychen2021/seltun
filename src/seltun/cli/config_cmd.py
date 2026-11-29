"""The ``seltun config`` commands: ``edit``, ``set`` and ``unset``. They work as ``mkctl config`` works.

A command that changes the file checks the new text with :meth:`~seltun.config.Config.parse` first. The check uses the same strict rules as the daemon. Thus a wrong key or a wrong value cannot reach the file. After a change, the command makes a running daemon read the file again.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import tomlkit
import typer
from tomlkit.exceptions import TOMLKitError

from ..config import EXAMPLE_CONFIG, Config
from ..control import request
from ..support.console import print_info, print_success, print_warning
from ..support.errors import DaemonNotRunning, SeltunError
from ._errors import handle_errors

config_app = typer.Typer(
    no_args_is_help=True,
    help="Edit the config file: open it in an editor, or set or remove one key.",
)


def _path(ctx: typer.Context) -> Path:
    return ctx.obj.config_path


def _parse_value(text: str) -> Any:
    """The value is TOML. A word that is not TOML is a string."""
    try:
        return tomlkit.parse(f"v = {text}")["v"]
    except TOMLKitError:
        return text


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8-sig") if path.exists() else ""


def _write_checked(path: Path, text: str) -> Config:
    """Check ``text``, then save it. Nothing is saved if the check fails."""
    config = Config.parse(text, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return config


def _split_key(key: str) -> tuple[str, str]:
    table, dot, name = key.partition(".")
    if not dot or not table or not name or "." in name:
        raise SeltunError(
            f"The key must have the form table.key, for example upstream.address. The value is {key!r}."
        )
    return table, name


def _control(path: Path) -> tuple[str, int] | None:
    """The control address in the file now. The daemon that runs has bound this address, also if the command changes it. ``None`` if the file has an error."""
    try:
        return Config.load(path).daemon.host_port
    except SeltunError:
        return None


def _reload(config: Config, control: tuple[str, int] | None) -> None:
    """Make a running daemon read the file again. A daemon that is not running reads the file when it starts. ``control`` is the address from before the change."""
    new = config.daemon.host_port
    if control is not None and control != new:
        print_warning(
            "[daemon].control changed. A daemon that runs keeps the old address until you restart it (`seltun daemon stop`, then `seltun daemon start`)."
        )
    try:
        status = request(control or new, "reload")
    except DaemonNotRunning:
        print_info(
            "The daemon is not running. It uses the change when it starts (`seltun daemon start`)."
        )
        return
    if status["error"]:
        print_warning(
            f"The daemon cannot use the config: {status['error']} Correct the problem, then run `seltun daemon reload`."
        )
        return
    print_success("The daemon uses the change.")


@config_app.command("set")
def config_set(
    ctx: typer.Context,
    key: str = typer.Argument(
        ...,
        help="The key, with a dot for a key in a table, for example upstream.address.",
    ),
    value: str = typer.Argument(
        ...,
        help="The value as TOML, for example '[\"a.exe\"]'. A word that is not TOML is a string.",
    ),
) -> None:
    """Set one key. The comments and the layout of the file stay."""
    path = _path(ctx)
    with handle_errors():
        table_name, name = _split_key(key)
        try:
            doc = tomlkit.parse(_read(path))
            table = doc.setdefault(table_name, tomlkit.table())
            table[name] = _parse_value(value)
            text = tomlkit.dumps(doc)
        except (TOMLKitError, TypeError, AttributeError) as exc:
            raise SeltunError(f"Cannot set {key}: {exc}") from exc
        control = _control(path)
        config = _write_checked(path, text)
        print_success(f"Set {key} = {tomlkit.dumps({name: table[name]}).strip()}")
        _reload(config, control)


@config_app.command("unset")
def config_unset(
    ctx: typer.Context,
    key: str = typer.Argument(
        ...,
        help="The key, with a dot for a key in a table, for example upstream.address.",
    ),
) -> None:
    """Remove one key from the file, so that the key has its default value."""
    path = _path(ctx)
    with handle_errors():
        table_name, name = _split_key(key)
        try:
            doc = tomlkit.parse(_read(path))
        except TOMLKitError as exc:
            raise SeltunError(f"{path}: {exc}") from exc
        table = doc.get(table_name)
        if not isinstance(table, dict) or name not in table:
            print_info(f"{key} is not in {path}. No change.")
            return
        del table[name]
        control = _control(path)
        config = _write_checked(path, tomlkit.dumps(doc))
        print_success(f"Removed {key}. It has its default value now.")
        _reload(config, control)


def _editor_command() -> list[str]:
    """``$VISUAL`` or ``$EDITOR``. The variable can have arguments, for example ``code --wait``."""
    editor = next(
        (v for name in ("VISUAL", "EDITOR") if (v := os.environ.get(name, "")).strip()),
        "notepad" if sys.platform == "win32" else "vi",
    )
    if sys.platform == "win32":
        return [w.strip('"') for w in shlex.split(editor, posix=False)]
    return shlex.split(editor)


def _open_in_default_app(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606
        return
    # `open -t` opens the file in the default text editor of macOS.
    argv = ["open", "-t"] if sys.platform == "darwin" else ["xdg-open"]
    try:
        subprocess.run([*argv, str(path)], check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SeltunError(f"Cannot open {path} in the default app: {exc}") from exc


@config_app.command("edit")
def config_edit(
    ctx: typer.Context,
    gui: bool = typer.Option(
        False,
        "--gui",
        help="Open the file in the default app of the system. The command does not wait for the app.",
    ),
) -> None:
    """Open the config file in $VISUAL or $EDITOR (notepad on Windows, vi on other systems). The command waits for the editor, then checks the file and makes a running daemon read it."""
    path = _path(ctx)
    with handle_errors():
        if not path.exists():
            # Give the editor a file with all the keys, their defaults and what they do.
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(EXAMPLE_CONFIG, path)
        print_info(f"Config file: {path}")
        if gui:
            _open_in_default_app(path)
            print_info(
                "The command does not wait for the app. After you save the file, run `seltun daemon reload` to make a running daemon use it."
            )
            return
        control = _control(path)
        argv = _editor_command()
        try:
            result = subprocess.run([*argv, str(path)])
        except OSError as exc:
            raise SeltunError(f"Cannot start the editor {argv[0]!r}: {exc}") from exc
        if result.returncode:
            raise SeltunError(
                f"The editor {argv[0]!r} stopped with code {result.returncode}."
            )
        try:
            config = Config.load(path)
        except SeltunError as exc:
            print_warning(f"The daemon cannot use the file: {exc}")
            return
        _reload(config, control)


__all__ = ["config_app"]
