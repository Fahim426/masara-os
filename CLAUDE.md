# Claude Code instructions

Follow [AGENTS.md](AGENTS.md). It is the single source of project rules for every coding agent (Codex, Claude Code and others). Do not duplicate or override its rules here.

Before changing code, read [PROJECT_STATUS.md](PROJECT_STATUS.md) for the current phase, last checkpoint and remaining work, then the phase completion report it links.

Local notes for this workspace:

- `.local/private` holds generated credentials, the TLS key and database secrets. It must stay readable only by the Windows account that runs the workspace. Never print, copy or commit its contents.
- Use the commands in [README.md](README.md) to start, stop, migrate and test. Run the backend and browser suites sequentially.
- Update PROJECT_STATUS.md at each internal checkpoint so another agent can resume.
