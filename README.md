# Usamon

Usamon is a small, optionally always-on-top desktop window for Windows and Linux. It shows Codex’s 5-hour and weekly usage with reset dates and wall-clock times. Each YAML account gets its own card. Resets default to the computer’s local time zone. Set `timezone: America/Los_Angeles` or another IANA time zone to use the same clock across devices.

## Download

Download the Windows or Linux x86-64 archive from [GitHub Releases](https://github.com/Pop101/Usamon/releases). Extract the whole archive, then run `Usamon.exe` on Windows or `./usamon` on Linux. The Linux bundle is built on Ubuntu 24.04 and requires an X11 or XWayland desktop. The archives include Python and Tk. Provider CLIs such as Codex and Kimi still use their own installations and sign-ins.

The Windows archive also includes `usamon-cli.exe` for terminal output, status-line commands, and credential setup. On Linux, use the same `usamon` executable for those commands.

## Run on Windows

Install Python 3.10+ with Tcl/Tk. In PowerShell, from this checkout:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\usamon.exe
```

`usamon.exe` is the windowed launcher and can be opened directly from Explorer or used as the target of a shortcut.

## Run on Linux

Install Python 3.10+, its venv package, and Tkinter. On Debian or Ubuntu:

```sh
sudo apt install python3-tk python3-venv
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/usamon
```

On Fedora the Tkinter package is `python3-tkinter`. Run the widget inside your desktop session. Pinning depends on the desktop’s window manager.

Use `python -m usamon --once` for terminal output or `python -m usamon --demo` for a sample widget. Run those commands with the virtual environment’s Python, or use the installed `usamon-cli` command.

## Color schemes

Open **⋯ → Palette** to try twelve palettes. The menu selection applies immediately and lasts for the current run. Set `theme` in YAML to choose the startup palette. Valid keys are `plum-peach`, `ember`, `pine`, `deep-sea`, `graphite`, `amethyst`, `rosewood`, `solar-gold`, `paper`, `glacier`, `mint`, and `high-contrast`.

## Configure accounts

The first launch creates a Codex entry at `%APPDATA%\Usamon\config.yaml` on Windows or `${XDG_CONFIG_HOME:-~/.config}/usamon/config.yaml` on Linux. Open it with **⋯ → Open YAML config** (Ctrl+E) and copy entries from [config.example.yaml](config.example.yaml). Use **Refresh** (Ctrl+R) after saving. You can also choose another file with `--config PATH` or `USAMON_CONFIG`.

Each account needs a unique `id` and `provider`. Use `name` to distinguish multiple accounts. An account can use its own CLI profile, token environment variable, or status-line snapshot. Use forward slashes or single quotes for Windows paths in YAML. Relative paths are resolved from the YAML file’s directory. The widget refreshes every five minutes by default. The **Refresh** button shows the age of the last successful refresh. The **⋯** menu has separate controls for pinning, transparency, and the native title bar. Use `always_on_top`, `transparent`, and `title_bar` in YAML to set the startup defaults. Set `opacity` to adjust translucency when transparency is on. Windows shows clear gaps between panels in either title-bar mode. Linux uses whole-window translucency with the title bar shown and also clears the gaps in borderless mode on X11 or XWayland. Translucency depends on the compositor. Drag the **Usamon** heading or an account heading to move the widget. Use the lower-right grip to resize it in borderless mode. Press Ctrl+T to toggle the title bar or Ctrl+W to close the widget.

| Provider | Data source and setup |
| --- | --- |
| `codex` | Uses the installed Codex CLI’s signed-in ChatGPT profile and reads the App Server’s rate-limit method. Add `codex_home` to select a separately signed-in Codex profile. `executable` can point to a specific CLI binary. [Codex App Server](https://learn.chatgpt.com/docs/app-server) |
| `claude` | Uses the Claude Code status line. Configure it once for each profile as described below. [Claude Code status line](https://code.claude.com/docs/en/statusline) |
| `google` | Uses the Antigravity CLI status line for consumer subscriptions. Configure it for each profile as described below. Gemini API keys and existing Code Assist subscriptions have separate setups below. [Antigravity status line](https://antigravity.google/docs/cli/statusline/) · [Google’s consumer migration notice](https://developers.google.com/gemini-code-assist/docs/deprecations/code-assist-individuals) |
| `kimi` | Use `source: cli` to read usage from a signed-in Kimi Code CLI profile. The API-key source uses `KIMI_API_KEY` by default and supports `region: china`. Plans and interfaces expose different windows. [Kimi plan benefits](https://www.kimi.com/en/help/kimi-code/benefits) |
| `glm` | Uses a Z.ai or Zhipu **Coding Plan** key from `token_env` (default `ZAI_API_KEY`). Set `region: china` for Zhipu. [Z.ai quota endpoint](https://github.com/zai-org/ZCode/blob/main/docs/coding-plan-quota-remaining-api.md) |
| `openrouter` | Reads the OpenRouter account-wide USD credit balance using a management key from `token_env` (default `OPENROUTER_MANAGEMENT_KEY`). [OpenRouter Credits API](https://openrouter.ai/docs/api/api-reference/credits/get-credits) |
| `credits`, `json`, `manual` | Map a balance, usage, or window from your own source using the meter setup below. |

Set key values in the environment that launches Usamon. For example, a PowerShell session can set `$env:ZAI_PERSONAL_KEY = 'your-key'` before launching the widget. Use `export ZAI_PERSONAL_KEY='your-key'` in a Linux shell. The YAML holds the variable names. To use the OS credential store, run `usamon-cli --set-secret <name>` in a terminal, then set `token_secret: <name>` instead of `token_env`. Windows uses Credential Manager. Linux can use a desktop keyring or continue using environment variables.

### Claude Code and Google Antigravity profiles

Merge a `statusLine` entry into the CLI profile’s settings JSON. The command must resolve to the installed `usamon-cli` executable. If it is outside PATH, use its absolute path. In JSON a quoted Windows path can use forward slashes, for example `"command": "\"C:/path/to/.venv/Scripts/usamon-cli.exe\" --claude-status claude-personal"`.

Claude Code uses `~/.claude/settings.json` or `CLAUDE_CONFIG_DIR/settings.json` for another profile:

```json
{
  "statusLine": {
    "type": "command",
    "command": "usamon-cli --claude-status claude-personal"
  }
}
```

Antigravity CLI uses `~/.gemini/antigravity-cli/settings.json`:

```json
{
  "statusLine": {
    "type": "command",
    "command": "usamon-cli --google-status google-personal",
    "stack_with_default": true
  }
}
```

Use the corresponding YAML account ID for each signed-in profile. If you switch accounts in a shared CLI profile, update the capture command’s account ID to match the signed-in account. If you already use a custom status line, its script can forward a copy of the JSON on stdin to the Usamon command and keep its own output. Use a command script so both readers receive the full payload.

Open a session in the relevant CLI. Claude publishes limits after the first API response in a subscription session. Antigravity publishes the available quota in its status-line data. Usamon shows the last sample and its timestamp. Only normalized usage rows and their sample time are written to the local cache. For externally produced snapshots, set `status_file` to a JSON file in the corresponding CLI’s status-line format.

For an existing Gemini Code Assist Standard or Enterprise subscription, use `provider: google` with `source: code_assist`. Set `token_env` to the name of an OAuth access-token variable or use `token_command` as a YAML argument list for a helper that emits a fresh access token on stdout. You can also configure `refresh_token_env`, `client_id_env`, and, if applicable, `client_secret_env` for a compatible OAuth client. Use `project` for the Cloud project if one is required. [Code Assist quota implementation](https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/code_assist/server.ts)

### Gemini API keys

Use `provider: google` and `source: gemini_api` for a Gemini Developer API key. Set `token_secret` or `token_env` (default `GEMINI_API_KEY`). The widget checks the key using the Models endpoint and shows the midnight Pacific reset for daily quotas. Project usage and active limits are available through the card’s **Open AI Studio** button. [Gemini API rate limits](https://aistudio.google.com/docs/rate-limits)

### Kimi Code CLI and local server

With `source: cli`, Usamon briefly starts a loopback-only Kimi Code CLI server to read usage. The CLI manages its own saved sign-in and refreshes it when needed. `kimi_home` selects another signed-in profile, and `executable` can select another CLI binary. Use a current Kimi Code CLI release with `kimi web --no-open` support.

If you already run the signed-in Kimi CLI web server, set `source: local`, set `url` to its loopback `/api/v1/oauth/usage` endpoint, and set `token_env` to the variable holding that server’s bearer token (default `KIMI_WEB_TOKEN`). This source can report monthly pools when available. [Kimi CLI server reference](https://moonshotai.github.io/kimi-code/en/reference/server-api.html)

### Add another credit or quota service

For `provider: credits` or `provider: json`, specify one of `url`, `file`, or `command`. URL sources use GET unless you supply a `request_json` body for a read-only query. The optional `token_env` or `token_secret` uses a Bearer header by default. Set `auth_header` and `auth_prefix` for APIs with a different convention. File sources read JSON. Command sources accept an argument list and read JSON from stdout. On Windows, use an executable or invoke the appropriate interpreter explicitly.

Each entry in `meters` can set `name`, `unit`, `balance`, `limit`, `used_amount`, `used_percent`, `remaining_fraction`, and `reset_at`. A `_path` suffix maps a field from JSON, using dot-separated keys and zero-based array indices such as `data.buckets.0.reset`. Reset values accept ISO 8601 with a time zone, Unix seconds, or Unix milliseconds. With `provider: manual`, fill in the values directly in YAML for services that only expose usage on a dashboard.

## Build a release bundle

Install the release dependencies on the platform you are building for and run PyInstaller from the checkout.

```sh
python -m pip install -e ".[release]"
python -m PyInstaller --noconfirm --clean scripts/usamon.spec
```

The bundle is written to `dist/Usamon`. Archive the entire directory so the launchers stay next to their runtime files.

## Verification

```sh
python -m unittest discover -s tests -v
python -m usamon --once --demo
```
