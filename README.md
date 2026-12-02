# Usamon

See how close you are to your AI usage limits and exactly when they reset. Usamon keeps your accounts in one small desktop widget for Windows and Linux.

**[Download Usamon](https://github.com/Pop101/Usamon/releases/latest)** · [Setup guide](docs/setup.md)

| Plum Peach | Glacier |
| --- | --- |
| <img src=".github/images/usamon-plum-peach.png" width="365" alt="Usamon in Plum Peach showing Codex, Claude Max, and Kimi Code usage bars and reset times"> | <img src=".github/images/usamon-glacier.png" width="365" alt="Usamon in Glacier showing GLM and Google Antigravity quotas and an OpenRouter credit balance"> |

## Overview

- Track Codex, Claude Code, Kimi Code, GLM Coding Plan, and Google Antigravity quotas, plus OpenRouter credit balances.
- Give each account its own card, including multiple profiles from the same provider. Add custom or manual meters for other services.
- Pin the widget above your work, toggle the title bar and transparency, and choose from 12 palettes. Reset times use your local time zone by default.

## Setup

1. Extract the full archive and run `Usamon.exe` on Windows or `./usamon` on Linux (X11 or XWayland).
2. The default account uses your signed-in Codex CLI profile. To add accounts, open **⋯ → Open YAML config** and copy entries from [config.example.yaml](config.example.yaml).

Try it with sample data by running `.\Usamon.exe --demo` in PowerShell or `./usamon --demo` on Linux.
