# Pi dotfiles

My setup for the [Pi coding agent](https://github.com/earendil-works/pi). I use it for programming, research and study. This repository contains the parts I keep under version control, not a complete installation.

## What’s here

| Directory | What it contains |
| --- | --- |
| [extensions/](extensions/) | Tools and interface changes, including interactive questions, quizzes and browser controls |
| [agents/](agents/) | Instructions for specialized agents such as the researcher and diagram makers |
| [skills/](skills/) | Workflows for reading PDFs, debugging web apps, analyzing sessions and creating visuals |

For a small example, see [quiz.ts](extensions/quiz.ts). For a workflow that spans multiple files, compare the [visualization skill](skills/visualize/) with the [SVG maker](agents/svg-maker.md).

## Reusing parts

Start with one skill or extension rather than replacing your entire `~/.pi/agent` directory. Check its dependencies, local paths and required tools first. Extensions run code with your user permissions, so review them before loading them.

Some components have their own licenses, including [interactive subagents](extensions/interactive-subagents/LICENSE) and [observational memory](extensions/observational-memory/LICENSE).
