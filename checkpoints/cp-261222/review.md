# Checkpoint cp-261222

Range: the whole history, up to `415f1b9` (47 commits, 61 files). Previous: none.
Checks: `uv run format.py`, `uv run type_check.py`, `uv run pytest` (25 pass, 1 skip) and `cargo test --manifest-path native/Cargo.toml` (42 pass) pass on Windows. On this checkout, `cargo fmt` changes the line endings of each Rust file (M16). The macOS code was not compiled, and its tests do not compile (M1).

## What changed

- Core: the `seltun` CLI and the `seltund` daemon (Wintun, half-default routes, `ipstack`, owner lookup, SOCKS5 and HTTP upstream, control channel).
- Windows network behavior: interface metric, Internet test of Windows, DNS servers of the adapter, skip of disconnected interfaces.
- macOS: utun, libproc, launchd, scoped default route, open-file limit.
- Process selection: `re:` entries with `fancy-regex` and the `plain:` prefix.
- `seltun config edit|set|unset` (PR #1).
- Daemon operation: reliable stop, 10 MB log limit, `ipstack` log filter, detection of stale autostart entries.
- Scripts and tools: `scripts/install.py`, `scripts/uninstall.py`, `format.py`, `type_check.py`, Claude skills.

## Problems found

These need your decision.

F1. `native/daemon/src/forward.rs:326`: the daemon keeps the TCP defaults of `ipstack`. An idle TCP connection gets a reset after 60 s. This applies to each process on the computer, not only to the selected ones (SSH, IMAP, WebSocket, database connections). A throwaway test with an in-memory device showed the reset at 60.00 s. The code of `ipstack` also forces the end of a half-closed connection 5 s after the client closes its side (read in the code, not tested). Options: (a) set `TcpConfig` with a long `timeout` (for example 24 h) and a long `close_wait_timeout`, and turn on TCP keep-alive on the outbound socket, so that a dead peer still ends the flow; (b) the same with config keys in `[tun]`. Recommended: (a), because a user has no reason to tune these values.
F2. `native/daemon/src/control.rs:61`: the control port runs each line of a connection, and continues after a line that is not a request. A web page can send an HTTP `POST` to `127.0.0.1:7898` with `{"cmd":"shutdown"}` in the body. A test sent this request to a real `seltund`, and the daemon stopped. Then the selected processes go direct. Options: (a) close the connection at the first line that is not a valid request (small, same protocol; an HTTP request starts with such a line); (b) also require a secret from a file of the user (changes the protocol). Recommended: (a). It stops web pages. Local programs of the same computer can still send commands.
F3. `native/daemon/src/forward.rs:152`: nothing excludes the upstream proxy from the selection. A broad entry, for example `re:^(?!chrome).*\.exe$`, selects the proxy. The daemon then sends the connections of the proxy back to the proxy, without end (read in the code, not run). The same applies to `seltund` itself if the upstream is not on loopback. Options: (a) never proxy a flow of the process that listens on `[upstream].address`, or of the daemon; (b) only tell this in `config.example.toml`. Recommended: (a), with (b) for a proxy that uses more than one process.
F4. `native/daemon/src/daemon.rs:108`: each change of the config that the daemon reads removes the adapter and makes it again. This includes `seltun config set processes.names ...`. All TCP connections through the adapter break, for all processes. Options: (a) replace the matcher and the upstream in the running data path, and make the adapter again only for a change of `[tun]`; (b) keep, and tell this in the output of `seltun config`. Recommended: (a). New connections use the new list, as `docs/daemon.md` already says for `switch on`.
F5. `native/daemon/src/main.rs:67`: a config error at the start stops `seltund`. The message goes only to stderr, thus with autostart or `seltun daemon start` the log stays empty (tested). The CLI then tells the user to read this log. `docs/daemon.md` says that the daemon reports a config error and continues. Options: (a) write the error to the log, start with the default control address, and report the error in `seltun status`; (b) write the error to the log and stop as now. Recommended: (a). If `[daemon].control` is not the default, the CLI cannot reach the daemon in this state, thus read only this key in a tolerant way.
F6. `src/seltun/cli/config_cmd.py:48`: the CLI does not check regular expressions. `seltun config set processes.names '["re:("]'` writes the file, and the daemon rejects it. The module text of this file says that a wrong value cannot reach the file. Options: (a) add `seltund --check-config` and let the CLI call it after its own check; (b) keep, and correct the module text and `docs/daemon.md`. Recommended: (a), because it also finds a difference between the two checks (see M5).

## Minor problems

I fix these after your approval ("approve all", or the numbers to skip or change).

- M1. `native/daemon/src/platform/macos.rs:452`: the test uses `selected()` as before its return type changed (`canonicalize` gets an `Option`, and `.is_none()` is on a `Result`), thus the macOS tests do not compile. Fix: add the missing `unwrap()` calls.
- M2. `native/daemon/src/socks.rs:157`: the UDP relay socket binds to `127.0.0.1`. UDP fails for an upstream that is not on loopback, or that is `[::1]`. Fix: bind the unspecified address of the family of the relay.
- M3. `native/daemon/src/forward.rs:152` and `:228`: if the owner lookup panics, the flow goes direct, also for a selected process. Fix: end the flow, as for a matcher error.
- M4. `src/seltun/cli/__init__.py:218`: a `state.json` with bad content gives a traceback in `seltun status`. A config file that is not UTF-8 also gives a traceback (`src/seltun/config.py`). Fix: raise `SeltunError`.
- M5. `src/seltun/config.py:34`: the CLI accepts values that the daemon rejects: a host name (`localhost:1080`), a port above 65535, an `mtu` outside 0 to 65535. Fix: the same checks as in `config.rs`, and add them to `test_config_rejects_mistakes`.
- M6. `src/seltun/control.py:25`: a daemon that needs more than 30 s for `reload` is reported as "not running". Fix: a different message for a timeout after the connection.
- M7. `src/seltun/cli/__init__.py:289`: with autostart, `seltun --config X daemon start` ignores `--config` and `--state` without a message. Fix: warn.
- M8. `src/seltun/autostart.py:145`: `registered()` does not decode XML entities, but `registered_program()` does. Fix: use `unescape` for both.
- M9. `scripts/uninstall.py:35`: the script reads the UTF-8 output of `seltun paths` with the code page of the system. With a user name that is not ASCII, `--purge` removes nothing and tells nothing. Fix: `encoding="utf-8"`.
- M10. `scripts/install.py:207`: if `uv tool install` fails, the daemon stays stopped. Fix: start it again in a `finally` block.
- M11. `native/daemon/src/platform/windows.rs:496`: after a change to a network without IPv6 DNS servers, the adapter keeps the old IPv6 servers. Fix: remove them.
- M12. `docs/daemon.md:117` and `config.example.toml:4`: the text says that the daemon does not change the traffic of the other processes. But ping always gets a reply, protocols other than TCP, UDP and ICMP are dropped, and a connection that the server refuses looks accepted first. Fix: add these to "Limits" and correct the sentence.
- M13. `docs/daemon.md:94` and `native/daemon/src/control.rs:3`: "only one instruction" is wrong, because `shutdown` also exists. Fix: correct both.
- M14. `AGENTS.md`: an old copy of `CLAUDE.md` (no `uninstall.py`, no `--managed-python`). Fix: replace the content with a link to `CLAUDE.md`.
- M15. `CLAUDE.md:51` does not list `logfile`. `src/seltun/cli/config_cmd.py:1` and `CLAUDE.md` refer to other projects (`mkctl`, "a sibling CLI project") that a reader does not know. Fix: add the module, and remove the references.
- M16. The repo has no `.gitattributes`, and `native/rustfmt.toml` sets LF. On a checkout with CRLF, `format.py` marks each Rust file as changed. Fix: add `* text=auto eol=lf`.
- M17. `native/daemon/src/platform/windows.rs:241`: each owner lookup copies the whole socket table. Fix: borrow it.
- M18. Tests of trivial code or constants: `dns_flows_have_a_short_idle_time`, `port_and_ip_decode_network_order`, `owners_default_is_empty`. The two `reload` tests in `native/daemon/src/daemon.rs:342` repeat `control_reload_follows_the_state_file`. Fix: remove the three trivial tests and the two `reload` tests. `broken_config_is_reported_and_keeps_state` stays.

## Needs your check

I could not settle these. Each needs a run on your side.

C1. `native/daemon/src/platform/macos.rs:92`: the owner lookup reads only sockets of the family `AF_INET`. A dual-stack socket (`AF_INET6` with an IPv4 destination) can have the family `AF_INET6`. Java programs use such sockets. A selected process then goes direct. On Windows, a test showed no such problem. Check: on macOS, put the file name of your `python3` executable (from `ps -axo comm` while it runs) in `[processes].names`. Run `seltun daemon stop`, then `sudo RUST_LOG=seltund=debug,ipstack=error native/target/release/seltund --config "$HOME/Library/Application Support/seltun/config.toml" --state "$HOME/Library/Application Support/seltun/state.json"` after a release build. With the switch on, run in a second terminal `python3 -c "import socket; s=socket.socket(socket.AF_INET6); s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0); s.connect(('::ffff:1.1.1.1', 443))"`. A problem if: the log has no `proxy` line for `1.1.1.1:443`. Then: I also read `AF_INET6` sockets with IPv4-mapped addresses.
C2. `docs/daemon.md`: on Windows, the DNS Client service (`svchost.exe`) usually sends the DNS queries of a program. The DNS of a selected process then does not go through the proxy, also with `udp = true`. Check: in an elevated PowerShell, run `seltun daemon stop`, then `$env:RUST_LOG="seltund=debug,ipstack=error"; seltun daemon run`. With `names = ["curl.exe"]` and the switch on, run `ipconfig /flushdns` and `curl.exe https://example.com` in a second terminal. A problem if: the log has a `proxy` line for port 443 but none for port 53. Then: I add this to "Limits" (see "Where to Look - 3" for more).
C3. `src/seltun/autostart.py`: the CLI decodes the output of `schtasks` with the ANSI code page. If the console code page is different and your user name is not ASCII, the path in the task can look wrong, and `seltun daemon start` then says that autostart is stale. Check: only if you have such a system, run `seltun status` after `seltun autostart enable`. A problem if: a `problem` line about autostart shows. Then: I read the XML with the code page of the console.

## Past concerns, checked again

There is no review history. These are the rules of `CLAUDE.md`.

- Python and Rust config rules are the same: they are not (M5, F6).
- Docs agree with the code: see F5, M12, M13, M14, M15.
- No proxy software named, at most two leading dots, the two versions equal (0.1.0), no hard line wraps: none found.
- ASD-STE100: I did not check the text against the standard itself.

## Where to look

### Where to Look - 1: All traffic of the computer goes through the daemon

What: to steer some processes, the daemon relays each IPv4 TCP and UDP flow of all processes in a userspace stack. The project says that other processes keep their usual path.
Why now: F1, F4, M11 and M12 all change the behavior of processes that you did not select.
Options: (a) keep the design, and make "no visible change for other processes" a stated requirement with tests; (b) redirect only the selected processes with the Windows Filtering Platform, which needs a signed kernel driver; (c) keep and only document the limits. Recommended: (a), because (b) is a much larger project and (c) leaves seltun risky to keep on.
Scope: `native/daemon/src/forward.rs`, `native/daemon/src/daemon.rs`, `docs/daemon.md`.

### Where to Look - 2: Test of the data path

What: `forward::run` accepts any device, but no test drives it with packets. `handle_tcp`, `handle_udp` and the relays have no test.
Why now: F1 is in this path, and an in-memory device found it in 60 s.
Options: (a) add tests that send packets to `forward::run` through an in-memory device, with a stub upstream; this needs a way to fake the owner lookup and the direct socket; (b) keep manual tests on real computers. Recommended: (a), before the next feature.
Scope: 1 to 3 files. Entry points: `native/daemon/src/forward.rs`, `native/daemon/tests/daemon.rs`.

### Where to Look - 3: What seltun promises for a selected process

What: some traffic of a selected process does not go through the proxy: IPv6, LAN, DNS through the system resolver (C2), a flow with no known owner, and all traffic while the daemon is stopped or failed.
Why now: the code already ends a flow when a regular expression fails, to not leak it. The other cases go direct. The two choices do not agree.
Options: (a) best effort: say this clearly in `README.md`; (b) no leak: add IPv6 routes, capture DNS, and block what seltun cannot proxy, which is much more work and can break the network of the user. Recommended: (a) now, and IPv6 later if you need it.
Scope: `README.md`, `docs/daemon.md`; for (b), most of the daemon.

### Where to Look - 4: The elevated daemon reads files of the user

What: the daemon runs as administrator or root, from a directory that the user can change, with a config file and a log path that the user can change. The control port has no authentication.
Why now: the macOS support added a root daemon and a sudoers rule. `docs/macos.md` tells the risk, `docs/daemon.md` does not.
Options: (a) accept this for a tool of one user, and document it on both pages; (b) install the daemon and its config in protected directories, which makes install and update need elevation each time. Recommended: (a).
Scope: `docs/daemon.md`; for (b), `scripts/install.py`, `src/seltun/autostart.py`, `src/seltun/paths.py`.
