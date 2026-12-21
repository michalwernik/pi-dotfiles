# Pi dotfiles

My [Pi coding agent](https://github.com/earendil-works/pi) setup on NixOS for programming, research and study. This is a collection of dotfiles, not a complete installation.

[Credits and upstream projects](CREDITS.md) · [Restore on NixOS](restore/README.md)

## What’s here

| Directory | What it contains |
| --- | --- |
| [extensions/](extensions/) | Tools and interface changes, including interactive questions, quizzes and browser controls |
| [agents/](agents/) | Instructions for specialized agents such as the researcher and diagram makers |
| [skills/](skills/) | PDF and video readers, Discord, Obsidian, browser debugging, session analysis and visualization |
| [restore/](restore/) | [NixOS restore instructions](restore/README.md), settings templates and source snapshots of the external Research Hub and read-only iCloud adapter |

The restore instructions target Pi 1.10.0, Node 22.23.2 and tmux 3.6a. Credentials, private notes, sessions, downloaded models, browser profiles and system binaries are intentionally excluded. Review [AGENTS.md](AGENTS.md) before using this setup with another vault.

For a small example, see [quiz.ts](extensions/quiz.ts). For a workflow that spans multiple files, compare the [visualization skill](skills/visualize/) with the [SVG maker](agents/svg-maker.md).

## Reusing parts

Start with one skill or extension rather than replacing your entire `~/.pi/agent` directory. Check its dependencies, local paths and required tools first. Extensions run code with your user permissions, so review them before loading them.

Some components have their own licenses, including [interactive subagents](extensions/interactive-subagents/LICENSE) and [observational memory](extensions/observational-memory/LICENSE).
