# seltun

seltun sends the traffic of selected Windows or macOS processes to a local proxy. A system-wide TUN adapter steers all traffic of the computer. seltun steers only the processes that you select.

When seltun is on, a daemon creates a TUN adapter (Wintun on Windows, utun on macOS). The daemon sends the traffic of the selected processes through the adapter to the proxy that you configure (SOCKS5 or HTTP). All other traffic keeps its usual path.

A CLI sets the switch to on or off. The switch keeps its state when the computer starts again.

The tool works on Windows and macOS. See [docs/daemon.md](docs/daemon.md) and [docs/macos.md](docs/macos.md) for more information.

## Install

Make sure that you have [uv](https://docs.astral.sh/uv/) and a Rust toolchain. The install compiles the daemon and downloads the pinned Wintun driver DLL.

```sh
uv run path/to/seltun/scripts/install.py
```

This command installs seltun with `uv tool install` and puts `seltun` on `PATH`. On Windows, the package contains `seltund.exe` and `wintun.dll`. If autostart is installed, the script stops the daemon before the install and starts it again after the install. The script installs seltun with a Python that uv manages. A Python from the system (for example from Homebrew) can change its version, and the install directory of the daemon then changes. If the autostart entry does not start the installed daemon, the script runs `seltun autostart enable` again. On Windows, this step needs an elevated terminal. On macOS, `sudo` asks for your password.

On macOS, the script also signs the daemon `seltund` with a self-signed certificate. The script creates the certificate in the login keychain on the first run. With a stable signature, macOS keeps the background item and the permissions of the daemon after each new build. See [docs/macos.md](docs/macos.md).

To uninstall seltun, run the command below. It stops the daemon, removes autostart, and removes the tool. With `--purge`, it also removes the config file, the switch state, the log and, on macOS, the signing certificate. On Windows, use an elevated terminal.

```sh
uv run path/to/seltun/scripts/uninstall.py [--purge]
```

## Use

1. Run `seltun init`. It creates the config file if the file is missing. On Windows, it downloads `wintun.dll` if the file is missing. `seltun paths` shows the location of the config file. To change the file later, run `seltun config edit` (opens `$VISUAL` or `$EDITOR`), `seltun config set upstream.address 127.0.0.1:7897` or `seltun config unset upstream.address`. Each command checks the file and makes a running daemon read it again. `seltun config edit --gui` opens the default app of the system.
2. In the config file, write the processes to steer in `[processes].names`. Use file names, for example `哔哩哔哩.exe`, full paths, or regular expressions that start with `re:`, for example `re:^chrome.*\.exe$`. The prefix `plain:` is optional. It makes an entry a file name or a full path, also if the name starts with `re:`.
3. On Windows, open an elevated terminal and run `seltun autostart enable` one time. After this step, the daemon starts at each login with administrator rights. On macOS, run the same command in a usual terminal: `sudo` asks for your password one time. The daemon then runs as root and starts with the computer.
4. Run `seltun daemon start` to start the daemon. No UAC prompt and no password prompt shows.
5. Run `seltun switch on` to steer the selected processes. Run `seltun switch off` to stop.

These commands are also available:

| Command | Result |
| --- | --- |
| `seltun status` | Shows the switch, the daemon, autostart, and the problem if there is one. |
| `seltun daemon run` | Runs the daemon in the foreground. On Windows, use an elevated terminal. On macOS, `sudo` asks for your password. |
| `seltun daemon stop` | Stops the daemon. The switch keeps its state. |
| `seltun daemon reload` | Makes the daemon read the config file and the switch again. |
| `seltun autostart disable` | Removes autostart. On Windows, use an elevated terminal. On macOS, `sudo` asks for your password, and the daemon stops. |
| `seltun --version` | Shows the version. |

The proxy sees all forwarded traffic as traffic of the process `seltund.exe` (`seltund` on macOS). The value of `[upstream].address` is the address of the proxy. The default value is 127.0.0.1:1080.

These files hold the data of seltun:

| What | Windows | macOS |
| --- | --- | --- |
| Config file | `%APPDATA%\seltun\config.toml` | `~/Library/Application Support/seltun/config.toml` |
| Switch state | `%LOCALAPPDATA%\seltun\state.json` | `~/Library/Application Support/seltun/state.json` |
| Daemon log | `%LOCALAPPDATA%\seltun\Logs\seltund.log` | `~/Library/Logs/seltun/seltund.log` |

The options `--config` and `--state` change the first two locations. The file [`config.example.toml`](config.example.toml) is the template with comments. The command `seltun init` copies it. seltun does not keep credentials, because a local proxy port does not use them. Thus there is no `secrets.example.toml` file.

## Build and test

Run `uv sync` to install the CLI in editable mode. This command does not build the daemon. Run `cargo build --release --manifest-path native/Cargo.toml` to build the daemon. Run it again after each change to the Rust code. On Windows, run `seltun init` one time to get `wintun.dll`.

These commands do the checks:

- `uv run pytest`
- `cargo test --manifest-path native/Cargo.toml`
- `uv run format.py`
- `uv run type_check.py`
