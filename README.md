# ps4-goldhen-mcp

The PS4 sibling of my [xbox360-mcp](https://github.com/kernel64/xbox360-mcp): a small tool that lets
Claude Code (or a build script) work on a jailbroken PS4 by itself while I develop homebrew.
It talks to what GoldHEN and ps4debug already offer on the console, plus a USB HDMI capture card on
the PC. Three ways to use it:

- as an MCP server, so Claude Code can deploy, launch and close apps, read logs, dig into crashes,
  poke memory and look at the TV on its own;
- from the command line (`ps4 ...`), for build scripts;
- as a Python library.

I use it on a base PS4 on firmware 5.05 with GoldHEN and ps4debug v1.1.19.

## Console side

- **GoldHEN** with its FTP server (port 2121) and klog server (port 3232) enabled.
- **BinLoader** enabled in GoldHEN (port 9090): the tool sends ps4debug through it.
- **ps4debug** (GoldHEN's fork, [v1.1.19](https://github.com/GoldHEN/ps4debug/releases)): it isn't
  resident and is gone after every boot, but you don't have to do anything about it (see below).

### The console prepares itself

GoldHEN itself does not survive a reboot on 5.05: someone has to run the exploit again on the console,
so `ps4_reboot` always needs a person nearby. Once GoldHEN is back, the rest is automatic.

After a boot, the first tool that needs ps4debug finds its port closed and sends it to the BinLoader
(the official release, downloaded once and checked against its SHA-256), then carries on. Launching or
closing an app loads the launch agent the same way. So an agent can start with `ps4_launch` or
`ps4_processes` on a console that was just switched on, and `ps4_status` shows what was loaded.

It stays polite on a shared console: one load at a time across all sessions (a machine-wide lock),
nothing is sent while another session holds the console reservation, in read-only mode, or when
GoldHEN's FTP does not answer (console off or in rest mode), and after a failure the same error is
returned for a minute instead of sending the payload again on every call. `PS4_AUTO_LOAD_PS4DEBUG=0`
turns it off; `ps4_load_ps4debug(force=true)` sends ps4debug again by hand.

Nothing learnt before a reboot is trusted after it: RPC stubs are only reused if they are still
mapped in the process, and cached symbol addresses are dropped on every new connection.

Don't "test" port 9090 with a bare connection (telnet, port scanner...): the BinLoader takes the
empty connection as a payload and stops listening until you toggle it again in the GoldHEN menu.

## Install

```powershell
git clone https://github.com/kernel64/ps4-goldhen-mcp
cd ps4-goldhen-mcp
uv sync
$env:PS4_HOST = "192.168.1.40"
uv run ps4 info
```

## With Claude Code

```powershell
claude mcp add ps4 --scope user -e PS4_HOST=192.168.1.40 -- uv --directory C:\path\to\ps4-goldhen-mcp run ps4-goldhen-mcp
```

`examples/CLAUDE-snippet.md` is the text I paste into a homebrew project's `CLAUDE.md`.

What Claude gets (46 tools, all prefixed `ps4_`):

- **console**: status (what answers, firmware, ps4debug version, running apps), load ps4debug, send a
  payload, notification on the TV, reboot;
- **files** (GoldHEN FTP): list, download, read a text file, upload (size checked), mkdir, rename,
  delete (system paths and GoldHEN's config are refused), incremental `ps4_deploy`;
- **apps**: installed apps with their names (param.sfo) and the running ones (title ID, pid);
  `ps4_install` / `ps4_uninstall` for your homebrew packages, `ps4_launch` starts an installed app by
  title ID and can wait for a log line, `ps4_close` closes the running one, `ps4_deploy` can launch
  after syncing;
- **logs**: everything the klog server streams (your `printf`, system services, kernel messages),
  collected in the background; `ps4_wait_for_log` blocks on a regex and stops early on a crash;
- **crashes**: the kernel's fatal-signal reports are parsed (signal, reason, registers, backtrace,
  modules) and every address is shown as `module+offset`; with your unstripped ELF (before
  `create-fself`) eboot addresses also get `function+offset file:line`;
- **screen**: HDMI photo, burst, clip with sound, background recording (contact sheets);
- **ps4debug**: processes, memory map, read/write/search memory, x86-64 disassembly, remote function
  calls, debugger (attach, breakpoints, watchpoints, threads, registers, events).

### Launching and closing apps

`ps4_launch("ABCD00001", wait_for="myapp: init ok")` starts an installed app with no one at the pad and
returns when the app prints that line (or crashes). The PS4 runs one game or app at a time, so the
running one is closed first (`replace=false` refuses instead). `ps4_close` closes it.

How it works: the server injects a 4.5 KB agent (`companion/agent.c`, freestanding, no imports) into
`ScePartyDaemon` through ps4debug, starts it as a thread and talks to it over TCP (port 9226, one text
command per line). The daemon already has the libraries needed, and the console keeps running if it
dies. The agent is loaded on demand and is gone after a reboot, like ps4debug; `ps4_agent` shows or
unloads it. Like GoldHEN's FTP and ps4debug, its port is open to the whole LAN: keep the console on a
network you trust.

Two things I learned the hard way on 5.05:

- `sceSystemServiceLaunchApp` must not be used. It replaces the user you give with -1; the app starts,
  then SceShellUI crashes a few seconds later ("Invalid User Id" in its app database code, error
  CE-36329-3 on the TV), whatever process calls it. The function to call is `sceLncUtilLaunchApp`,
  which the dynamic linker does not give by name: the server reads its address from the first `call`
  of the wrapper.
- its parameter is 0x18 bytes there (`{u32 size; s32 user; s32 attr; s32 crash_report; u64 flags}`),
  not the 0x20 bytes of OpenOrbis' header.

Only installed titles are started, and system titles (`NPXS...`) are refused.

### Installing your packages

**Disabled for now.** On my console an app installed this way would not start: the launch fails with
`0x8002000c` because the kernel cannot build the block map of the moved `app.pkg`
(`ufs_block_map_cache_create: failed ... [12]`, then `sceFsLvdAttach() failed`). Installing the same
file with GoldHEN's Package Installer works, so until the tool installs the way GoldHEN does (through
BGFT, which writes the package itself), `ps4_install` refuses unless `PS4_EXPERIMENTAL_INSTALL=1`, and
packages are installed by hand. `ps4_uninstall` is not affected.

`ps4_install(local_path="build\\myapp.pkg")` sends a package from the PC and installs it;
`console_path="/data/pkg/..."` installs one that is already on the console. It returns once the system
lists the app, with its name and version. `replace=true` closes and uninstalls an installed version
first (the system keeps its save data). `ps4_uninstall("ABCD00001")` removes one.

The system *moves* the package it installs into `/user/app/<TITLE_ID>/app.pkg` (GoldHEN's Package
Installer copies it), so for a console path the tool installs a copy and your file stays where it was.

These tools are for homebrew you build: packages with a retail title ID (`CUSA...`, `PLAS...` and the
other Sony prefixes) or a system one are refused, and `ps4_uninstall` only removes a retail game with
`allow_retail=true`, which an agent should only pass when you asked for it. Nothing is patched,
decrypted or unlocked.

The built agent is committed as text (`src/ps4_goldhen_mcp/_agent_blob.py`, base64 with its SHA-256,
checked at load time), so a clone works without a PS4 toolchain. After a change to `companion/agent.c`,
rebuild it with `uv run python companion/build.py` (clang and ld.lld from LLVM 18, or set
`PS4_LLVM_BIN`); the script also checks the blob is position independent. `tests/test_agent_blob.py`
then runs the real blob on Linux (WSL on Windows) against fake system functions.

## Configuration

| Variable | Default | |
|---|---|---|
| `PS4_HOST` | | console IP (required) |
| `PS4_FTP_PORT` / `PS4_KLOG_PORT` / `PS4_DEBUG_PORT` / `PS4_BINLOADER_PORT` | 2121 / 3232 / 744 / 9090 | |
| `PS4_TIMEOUT` | `10` | seconds |
| `PS4_DEPLOY_ROOT` | `/data/homebrew` | default target of `ps4_deploy` |
| `PS4_LOG_FILE` | | also append every klog line to this file |
| `PS4_READ_ONLY` | `0` | refuse anything that changes the console |
| `PS4_PS4DEBUG_BIN` | | use this ps4debug.bin instead of the cached official one |
| `PS4_AUTO_LOAD_PS4DEBUG` | `1` | load ps4debug by itself when a tool needs it |
| `PS4_AGENT_PORT` / `PS4_AGENT_HOST_PROCESS` | 9226 / `ScePartyDaemon` | the launch agent's port and the daemon it lives in |
| `PS4_LOCK_LEASE` | `600` | reservation lease, seconds |
| `PS4_OWNER` | project folder | name other sessions see when you hold the console |
| `PS4_CAPTURE_VIDEO` / `PS4_CAPTURE_AUDIO` | auto | capture device names (DirectShow) |
| `PS4_CAPTURE_SIZE` / `PS4_CAPTURE_FPS` / `PS4_CAPTURE_DIR` | 1920x1080 / 30 / `~/ps4-captures` | |
| `PS4_CAPTURE_SHARED` | `1` | `0` = every capture opens the card itself |
| `PS4_CAPTURE_PORT` | `8360` | port of the shared stream (same as the Xbox server, on purpose) |
| `PS4_CAPTURE_BROKER_IDLE` | `600` | the stream stops after this many seconds without a client |
| `PS4_CAPTURE_ENCODER` | `auto` | `nvenc` or `x264` to force one |

## Several sessions, one console

Same as the Xbox tool: anything that changes the console reserves it if it's free, `ps4_lock` reserves
it for a multi-step test and `ps4_unlock` frees it. The reservation is a file under
`~/.ps4-goldhen-mcp/locks/`, renewed by each call and dropped when the holder's process is gone or
after `PS4_LOCK_LEASE` seconds. `ps4 unlock --force` clears a stuck one.

GoldHEN's klog server only serves one client (the next one gets `failed to open klog [error: -16]`),
so the server holding it relays the lines to the other sessions and to `ps4 log` on a loopback port;
when it stops, the next one takes the console over. A plain `curl` or telnet on port 3232 still blocks
everyone.

## Watching the console while the agents capture

A capture card can only be opened by one program at a time, so a small background process owns it and
shares it, as in the Xbox server: the first capture starts it, every session uses it, and it stops by
itself after 10 minutes without anyone. It republishes the card as a local stream, and photos and
bursts get the card's own frames from it, untouched and instantly. It speaks the same protocol on the
same port (8360) as the Xbox server's: whichever server starts first owns the card and the other reads
its stream, so PS4 and Xbox sessions can capture at the same time. If the stream on that port comes
from another card (`PS4_CAPTURE_VIDEO` set to a second card), captures say so instead of showing the
wrong console: give the PS4 its own `PS4_CAPTURE_PORT`.

```powershell
uv run ps4 capture serve        # starts it if needed, keeps it running until `ps4 capture stop`
```

In OBS, add a **Media Source**, uncheck "Local File", and put `http://127.0.0.1:8360/hdmi.ts` as the
input with `mpegts` as the input format (`/xbox.ts` when the Xbox server started the stream: `serve`
prints the right one; both work on the PS4 server's stream). VLC opens the same address, and
`http://127.0.0.1:8360/` shows the picture in a browser. On Windows, `scripts\watch-vlc.bat` does all of
it. Don't add the card itself ("USB Video") as a source in OBS: that grabs it for OBS alone, and
captures fail with "in use".

The stream is H.264 + AAC (NVENC when there is a GPU for it, else libx264) with a keyframe every
second; recordings copy it without re-encoding. If the stream can't start (port taken), captures open
the card directly.

## Debugger events

After `ps4_debug_attach`, ps4debug connects back to the PC on TCP 755 to report breakpoints and
signals: allow Python on that port in the Windows firewall (private network).

## Command line

```powershell
uv run ps4 info
uv run ps4 ls /data
uv run ps4 put build\app.pkg /data/pkg/app.pkg
uv run ps4 install build\app.pkg --replace       # or a console path: /data/pkg/app.pkg
uv run ps4 uninstall ABCD00001
uv run ps4 deploy build\data /data/homebrew/myapp
uv run ps4 log -f --grep myapp
uv run ps4 wait "init ok" --timeout 60
uv run ps4 launch ABCD00001 --wait "init ok"      # arguments for the app go after --
uv run ps4 close
uv run ps4 symbolize build\eboot.elf 83288 7d3
uv run ps4 load-ps4debug
uv run ps4 capture photo
```

## Tests

`tests/mock_ps4.py` is a fake console (FTP, klog with history replay and a crash report, ps4debug with
a fake process, syscall wrappers, dlsym, debugger events and the launch agent):

```powershell
uv run --extra dev pytest
uv run --extra dev python tests/e2e_mcp.py   # the MCP server over stdio against the mock
```

## Credits

- ps4debug by [golden](https://github.com/jogolden/ps4debug), GoldHEN fork by ctn123 and SiSTRo. The
  client here is written from the protocol, helped by
  [PyPS4debug](https://github.com/Jay184/PyPS4debug) (0BSD) for the packet layouts.
- [GoldHEN](https://github.com/GoldHEN/GoldHEN) for the FTP, klog and BinLoader servers.
- [Orbis-Suite](https://github.com/OSM-Made/Orbis-Suite) and
  [ItemzFlow](https://github.com/LightningMods/Itemzflow) (GPL-3) were read to understand how apps are
  launched and killed (`sceLncUtilLaunchApp` with the foreground user, `sceSystemServiceKillApp`); no code
  was copied. The 0x18-byte launch parameter layout matches OSM-Made's
  [StubMaker](https://github.com/OSM-Made/StubMaker) headers and was checked against the console's own
  library.
