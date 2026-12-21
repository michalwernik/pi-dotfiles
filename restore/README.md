# Restore the Pi setup on Linux

This is a source backup, not a disk image. Review all extensions, skills and instructions first. Use a fresh account or an empty destination. Never overwrite an existing Pi installation or use `git clean -x` here: ignored files can include credentials. Install system dependencies using your preferred package manager. Provide Pi 1.10.0, tmux, Node 22.23.2 with npm, Python 3.10+, Git, ripgrep, Bash, curl, yt-dlp and FFmpeg on PATH.

## Base setup

Run in Bash **before starting Pi**. The settings template expects Research Hub at `~/Projekty/pi-research-hub`. If skipping that package, remove it from the template before activating settings. Adjust the model and provider to your accounts.

```bash
(
  set -eu
  umask 077
  test ! -e "$HOME/.pi/agent"
  test ! -e "$HOME/Projekty/pi-research-hub"
  mkdir -p ~/.pi ~/Projekty
  git clone https://github.com/michalwernik/pi-dotfiles.git ~/.pi/agent
  cd ~/.pi/agent
  cp -R restore/pi-research-hub ~/Projekty/
  cp restore/settings.example.json settings.json
  cp extensions/interactive-subagents/config.json.example extensions/interactive-subagents/config.json
  for d in extensions/{bash-guard,browser,visual-tools,web-fetch}; do
    (cd "$d" && npm ci --ignore-scripts --no-audit --no-fund)
  done
)
```

The subagent and memory extensions use Pi's provided packages at runtime. Use a separate checkout with dev dependencies for their tests. Start Pi inside tmux, sign in with `/login`, check `pi list`, `/reload` and `/skill:ego-discord` discovery. Do not issue live writes as a smoke test. `safe_bash` is a command filter, not a sandbox.

## Optional components

- **PDF:** from the repo root, `python3 -m venv skills/pdf-reader/.venv` then `skills/pdf-reader/.venv/bin/python -m pip install -r skills/pdf-reader/requirements.txt`.
- **Video:** the optional installer uses Nix, not a specific Linux distribution. Review and run `bash skills/video-reader/setup.sh` to fetch the speech models and build Whisper and Tesseract via Nix. The legacy transcript skill is a manual alias.
- **Visuals:** supply Chromium for your system and `rsvg-convert` from librsvg. Create `extensions/visual-tools/bin/` and symlink their executables there as `chrome` and `rsvg-convert`. Recheck after system updates. Browser automation also needs Playwright-compatible Chromium; do not restore cookies from Git.
- **Web search:** supply `NIMBLE_API_KEY` through a local secret manager. Research Hub uses this tool for non-GitHub searches.
- **Vault:** restore the private vault independently, including `~/Obsidian Vault/PI/AGENTS.md`. The vault skill requires these rules before writing.
- **Discord:** outside the repo create `~/.config/ego-discord/` (700), `guild` with the server ID and `token` (600) with the bot token. Use a secret manager or hidden terminal input. Never paste secrets into Pi. Review permissions and Message Content Intent. Test with `python3 -B skills/ego-discord/ego.py channels`. Optionally symlink `~/.pi/agent/skills/ego-discord/ego.py` as `~/.local/bin/ego`. Deletion requires separate user approval; the CLI compares plans, not identities.
- **Apple Calendar:** optional read-only MCP, Europe/Warsaw. The included wrapper uses `systemd-creds --user` and assumes `/run/current-system/sw/bin/`. If your system uses different paths, adjust the shebang and `BIN` in the wrapper before running it. With no existing installation, from the repo root:

```bash
(
  set -eu
  umask 077
  test ! -e ~/.local/share/pi-icloud && test ! -e mcp.json || exit 1
  mkdir -p ~/.local/share
  cp -R restore/pi-icloud ~/.local/share/
  (cd ~/.local/share/pi-icloud && npm ci --ignore-scripts --no-audit --no-fund)
  ~/.local/share/pi-icloud/calendar.py setup
  cp restore/mcp.example.json mcp.json
)
```

Enter an Apple app-specific password in the terminal, not the main password. Re-enrol on the new machine; never commit `icloud.cred`. Run `/reload` and check `/mcp`.

## Tests and maintenance

In a disposable checkout, from the repository root:

```bash
set -e
for d in skills/{video-reader,ego-discord} restore/pi-research-hub; do
  (cd "$d" && python3 -B -m unittest -v)
done
for d in extensions/{interactive-subagents,observational-memory}; do
  (cd "$d" && npm ci --ignore-scripts --no-audit --no-fund && npm test)
done
```

`restore/` is not live or auto-synced. After changes, compare the two external installations with the snapshots. Update only reviewed source files, manifests and lockfiles; never copy entire runtime directories back. Rebuild settings examples from non-secret fields only. Check `git diff --cached` and `git status --ignored` before pushing.
