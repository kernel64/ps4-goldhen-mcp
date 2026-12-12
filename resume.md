# resume.md — handover (read this first, before exploring)

## Goal
MCP server + CLI + Python library to drive a jailbroken PS4 (5.05, GoldHEN + ps4debug) from Claude Code
while developing homebrew (Harissa64). Sibling of `E:\IA-projects\xbox360-mcp` (same layout, same ideas).
Module map and project rules: `CLAUDE.md` (local, gitignored). User docs: `README.md`.
Console facts and past incidents: memory `ps4-console-lessons.md` (auto-loaded).

## Decisions not to re-discuss
- Launch/close apps only through the agent injected into `ScePartyDaemon` (`companion/agent.c`), which
  calls `sceLncUtilLaunchApp` with the foreground user. Never `sceSystemServiceLaunchApp` (drops the
  user, ShellUI crashes). Launch param on 5.05 = 0x18 bytes.
- `ps4_install` disabled (unless `PS4_EXPERIMENTAL_INSTALL=1`): `sceAppInstUtilAppInstallPkg` moves the
  FTP-written pkg and the app then fails to launch (0x8002000c). Packages go through GoldHEN's
  Package Installer. Do not retry BGFT init via ps4debug RPC in a system daemon (crashed the console).
- Never open an empty connection to port 9090 (disarms the BinLoader).
- klog serves one client: the server holding it relays to other sessions (loopback relay).
- Capture card ("USB Video" MS2109) is shared with the Xbox server. `broker.py` = one process per PC
  owns it and serves it on 127.0.0.1:8360 (`/hdmi.ts`, alias `/xbox.ts`, `/latest.jpg`, `/health`).
  Same protocol and port as xbox360-mcp's broker: first server to start owns the card, the other
  reads its stream. Keep both brokers compatible when changing either.

## Current state (2026-12-12)
- Pushed to `origin/main` (kernel64/ps4-goldhen-mcp), last commit `0839333` (shared capture stream).
  xbox360-mcp `fd0f93c` pushed with the matching broker fix.
- Tests: `uv run --extra dev pytest` → 54 passed (≈2.5 min; `tests/test_capture.py` uses ffmpeg lavfi);
  `uv run --extra dev python tests/e2e_mcp.py` OK.
- Shared stream verified on the real card: photo via stream, 3 s clip with audio, NVENC encoder.
- Working: FTP, deploy, klog (+relay), crash reports + DWARF symbolize, ps4debug memory/debugger,
  auto-load ps4debug, agent launch/close/uninstall, lock between sessions, HDMI capture.

## Next steps (none in progress)
- Real install that launches: BGFT from our own process (small homebrew/daemon pkg, like ItemzFlow),
  or drive GoldHEN's installer. An install test must launch the installed app.
- MCP servers already running keep the old capture code until their session restarts.

## Open questions
- None pending with the user.

## Rules recap (details in CLAUDE.md / global CLAUDE.md)
- Console shared with the Harissa64-PS4 session: message it before/after a test; ask the user's go
  before any test that launches or calls code. GoldHEN must be re-enabled by hand after a reboot.
- New feature: library → CLI → MCP, mock behaviour in `tests/mock_ps4.py` + a test.
- Commits: user as author only (noreply email), no Claude trailer; ask before pushing.
