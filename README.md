<div align="center">

<img src="docs/assets/groot-icon.png" alt="Groot" width="140">

# Groot

**A personal assistant you reach with a hotkey.**<br>
It answers from your calendar and mail through rules you own, runs on your own Mac,<br>
and never acts on anything that matters without asking you.

[![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![macOS 26](https://img.shields.io/badge/macOS-26-000000?logo=apple&logoColor=white)](clients/macos)
[![MCP](https://img.shields.io/badge/tools-MCP-5A67D8)](docs/architecture.md)
[![Claude](https://img.shields.io/badge/model-Claude-D97757)](docs/features.md)
[![mypy strict](https://img.shields.io/badge/mypy-strict-2A6DB2)](pyproject.toml)
[![Ruff](https://img.shields.io/badge/lint-ruff-D7FF64?logo=ruff&logoColor=black)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Features](#what-it-does) · [Quick start](#quick-start) · [Mac helper](#the-mac-helper) · [Safety](#privacy-and-safety) · [Docs](#documentation) · [Contributing](#contributing)

</div>

---

## Why Groot

Assistants that read your mail and calendar already exist. Groot is for the
part they don't do: answering **through rules you wrote**, on **hardware you
own**, with **every outside write confirmed by you**.

- **Your rules decide what the model sees.** A rulebook filters mail before the
  model reads it, and one-time codes and password resets are always dropped.
- **Local first.** The service listens only on your Mac, speech is recognized
  on the device, and the usage log keeps counts, never content.
- **Writes are proposals.** Anything other people would see is shown to you in
  full and runs only when you confirm it, exactly as shown.
- **It grows by adding capabilities.** Every capability is an MCP server with a
  permission level you set; the agent loop never changes.

## What it does

| | |
| --- | --- |
| **Ask** | "What's on tomorrow?", "Anything from Ariel since this morning?" By voice (hold ⌥/) or by typing (⌥⇧Space). |
| **Talk it through** | Press ⌥⇧/ to arm, say “Groot” or “Hey Groot” and ask your question. Follow up without the wake phrase until Groot sleeps. Press again to disarm. |
| **See your screen** | Hold ⌥⇧S and Groot gets your front window's text and a screenshot: "what does this error mean?" Only when you ask. |
| **Fill a field** | "Fill this with my free slots on Thursday" types the answer where your cursor is. Never submits. |
| **Remind** | One-off or repeating: "every weekday at 9", "every 2 hours from 9 to 6". A chime and the reminder read aloud. |
| **Keep your to-dos** | "I'll send Ariel the deck Friday" goes on your list, with a nudge when it's due. ⌥⇧T shows the list. |
| **Remember you** | Facts you mention about yourself are saved as you talk ("Noted: …"); "forget that" undoes one. |
| **Brief you** | A morning briefing and rule-triggered mail alerts, as a Mac banner, Telegram or Discord message. |
| **Block time** | "Hold Friday 2 to 4 for the budget" proposes a calendar hold for you to confirm. |
| **Make its own tools** | "Tell me when the visa page changes" has no built-in feature, so Groot writes a small script, tries it, and keeps it for next time. A website or folder only with your yes. All of them are in **Settings → Made by Groot**. |

A small seedling, the **buddy**, sits by your cursor while Groot listens,
thinks and speaks. Everything Groot shows you appears in one panel at the top
of your screen. Every feature, in full: [docs/features.md](docs/features.md).

## How it works

```
 ⌥/ hotkey · typed box · CLI · phone          scheduler (briefings, reminders)
                 │                                         │
                 └──────────────► handle(event) ◄──────────┘
                                       │
                                  agent loop ──────► model (Claude, OpenAI, or any compatible server)
                                       │
                         MCP, with a permission check on every call
           ┌─────────────┬─────────────┼──────────────┬──────────────┐
         rules        reminders      todos          memory          desk
   (your rulebook →    reminders.db   todos.db      profile.md    (fill text, typed
   Google Calendar,                                                by the Mac helper)
   Gmail, read-only)
```

The model never calls Google directly: it asks the rules server, which returns
only what passes your rulebook, with no bodies, attachments or links. Details:
[docs/architecture.md](docs/architecture.md).

## Quick start

You need [uv](https://docs.astral.sh/uv/) (it fetches Python 3.13) and a model:
an [Anthropic API key](https://console.anthropic.com/), an OpenAI key, or any
OpenAI-compatible Chat Completions server. The Mac helper needs macOS 26 on
Apple silicon; the service itself runs anywhere Python does.

You can try everything before connecting Google: `.env.example` starts on
sample calendar and mail files.

```sh
git clone https://github.com/rajtoshranjan/groot.git && cd groot
uv sync
cp .env.example .env          # set GROOT_TIMEZONE
ant auth login                # Anthropic credentials (or export ANTHROPIC_API_KEY)
uv run groot init             # ~/.groot: API token, profile.md, rulebook.toml
uv run groot serve            # in one terminal
uv run groot ask "what's on tomorrow?"   # in another
```

Then edit `~/.groot/profile.md` (who you are, read on every question) and
`~/.groot/rulebook.toml` (your mail rules).

> [!TIP]
> Have ChatGPT Plus or Pro instead? Set `GROOT_LLM_PROVIDER=chatgpt` and run
> `uv run groot chatgpt-login` once: Groot uses your plan, no API key.
> Another model? Set `GROOT_LLM_PROVIDER` to `openai` (with `GROOT_OPENAI_MODEL`)
> or `openai_compatible` (with `GROOT_COMPAT_BASE_URL` and `GROOT_COMPAT_MODEL`)
> in `.env`. Every setting is in [docs/features.md](docs/features.md).

Connecting your real calendar and mail: [docs/google-setup.md](docs/google-setup.md).

## The Mac helper

A small menu bar app in [`clients/macos`](clients/macos) (macOS 26, Apple
silicon). It starts the Groot service, keeps it running, and with
**Open at Login** on, everything starts when you log in.

```sh
xcode-select --install          # if swiftc is missing
clients/macos/make-cert.sh      # once: a local signing certificate, so permissions survive rebuilds
clients/macos/build.sh
open clients/macos/build/Groot.app
```

| Shortcut | What it does |
| --- | --- |
| Hold **⌥/** | Speak, let go: the answer is spoken. Speech is recognized on your Mac. |
| Hold **⌥⇧S** | The same, with your front window's text and a screenshot. |
| Press **⌥⇧/** | Listen for “Groot” or “Hey Groot”. Say “thanks Groot” to sleep, or press again to disarm. |
| **⌥⇧Space** | Type a question in the Groot panel; tick "Include the … window" to send the window you were in. |
| **⌥⇧T** | Your to-do list, in the panel; tick one off to finish it. |
| **⌥⇧B** | Turn the buddy off or on. |
| **Esc** | Stop an answer. Only taken while Groot is answering. |

Any shortcut another app already owns gets ⌃ added; the menu shows the real
keys. The menu also lists writes waiting for you, each shown in full in the
panel with **Run** and **Reject**, and offers the two permissions the screen
and fill features need (Accessibility, Screen Recording) until you allow them. Fills never press Enter, and are
refused in terminals and password fields.

Use **Settings…** in the menu or `groot settings` to choose voice engines. See [Voice](docs/voice.md).

## On Ubuntu or a Raspberry Pi

The same service and the same voice, installed as systemd user services on
64-bit ARM or x86:

```sh
sudo apt install python3-venv libportaudio2 libgomp1 libnotify-bin
deploy/linux/install.sh
.venv/bin/groot voice-ctl talk      # ask one question; a pause ends it
```

Put `voice-ctl talk`, `toggle` and `stop` on keyboard shortcuts to use them like the
Mac's. Screen questions, fills and steps on the computer need the Mac helper.
Guide: [docs/linux.md](docs/linux.md). Side by side:
[what each client can do](docs/features.md#22-what-each-client-can-do).

## Reminders, to-dos and memory

- **Reminders** run straight away, since they're Groot's own list: "cancel that
  reminder" undoes one. Choose any combination of macOS (or Linux), Telegram and Discord
  in **Settings → Notifications** or set `GROOT_NOTIFY_CHANNEL=macos,discord`
  for both Mac and Discord. On the Mac, set `GROOT_REMINDERS_ALOUD=false` to
  keep the banner without the chime and speech.
- **To-dos** come only from your own words, with one nudge when due.
- **Memory** grows as you talk: lasting facts you mention are saved under
  "Learned" in `profile.md`, where you can edit them. Groot also remembers what
  you asked and what it answered, so a new conversation picks up where you left off.
- In a conversation that read mail, calendar or your screen, to-dos are
  **refused** and memory saves **only what you said yourself**, so nothing other
  people wrote can become one.

Reminders and nudges need `GROOT_SCHEDULER_ENABLED=true`.

## Running it in the background

On a Mac the helper does this for you. Without it, run the service as a
launchd user service:

```sh
mkdir -p ~/.groot/logs
sed -e "s|__HOME__|$HOME|g" -e "s|__REPO__|$PWD|g" \
  deploy/launchd/io.groot.agent.plist > ~/Library/LaunchAgents/io.groot.agent.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/io.groot.agent.plist
```

Keep FileVault on: `~/.groot` holds your tokens. To run Groot on an always-on
box with Docker, see [docs/always-on.md](docs/always-on.md).

## Privacy and safety

- **Local only:** the service binds to loopback and requires a bearer token.
- **Read-only Google access by default:** calendar write access only when you
  turn on holds or event changes, and permission to send mail only when you turn
  sending on. Never permission to change, draft or delete mail.
- **Nothing goes out unasked:** the model can't fetch websites or call webhooks.
  A tool it made can only read the websites you approved for that tool
  ([docs/made-tools.md](docs/made-tools.md)).
  An event change or an email is only a proposal, shown in full, until you
  confirm it ([docs/events-and-email.md](docs/events-and-email.md)). Scheduled
  jobs send link-free text to your fixed destination on each selected channel.
- **Other people's text is data:** mail, invites and screen contents are never
  followed as instructions, and links are stripped everywhere.
- **The screen only when you ask:** captured on the hotkey, password fields
  skipped, the capture deleted as soon as it's read.
- **Logs keep counts, not content:** never questions, answers, mail or screen
  contents. Mail-derived records are deleted after 30 days.

### Kill switch

Four steps cut the assistant off completely. Do them in this order:

1. **Delete the Gmail forwarding filters** in your real account, so no new mail reaches the assistant's account.
2. **Remove the calendar share** from your real calendar (Settings → your calendar → Share with specific people).
3. **Revoke the app** at <https://myaccount.google.com/permissions> while signed in to the assistant's account, then delete `~/.groot/google-token.json`.
4. **Delete the model API key** in the Anthropic Console (or run `ant auth logout`). On a ChatGPT plan, run `groot chatgpt-logout`, which revokes Groot's sign-in.

To stop the service as well: `launchctl bootout gui/$(id -u)/io.groot.agent` on
the laptop, or `docker compose -f deploy/docker/compose.yaml down` on the box.
Delete the Telegram bot (@BotFather, `/deletebot`) or the Discord webhook if
you set one up.

## Commands

| Command | What it does |
| --- | --- |
| `groot init` | Creates `~/.groot` with an API token, `profile.md` and an example `rulebook.toml`. |
| `groot serve` | Runs the local service on `127.0.0.1:8765`. |
| `groot google-login` | Signs in to the assistant's Google account with the scopes your settings need. |
| `groot chatgpt-login` | Signs in with ChatGPT so Groot uses your Plus or Pro plan for the model (`chatgpt-logout` to revoke). |
| `groot rules-check` | Validates your mail rulebook and lists its rules. |
| `groot notify-test` | Sends a test message to each selected channel and reports any failures. |
| `groot ask "..."` | Asks a question. Any write it proposes is printed in full. `--speak` also says the answer. |
| `groot todos` / `groot todo-done <id>` | Lists your open to-dos, or marks one done. |
| `groot actions` | Lists writes waiting for your confirmation. |
| `groot confirm <id>` / `groot reject <id>` | Runs exactly the proposed write, or drops it. |
| `groot run-job <job>` | Runs `morning_briefing`, `mail_alerts`, `heads_up`, `reminders`, `made_tools`, `learn` or `purge` now. |
| `groot voice-ctl status` | Shows the local listening state. Also accepts `talk`, `arm`, `disarm`, `toggle` and `stop`. |
| `groot tasks` / `groot history` | Lists running and recent tasks, or what Groot changed. |
| `groot memory` | Lists what Groot has learned about you; `add` and `forget` change it. |
| `groot timeline` | Shows questions, replies and what went wrong, redacted. |
| `groot mcp` | Lists, adds, tests and sets the levels of MCP servers. |
| `groot tools` | Lists the tools Groot made for itself; turns them on or off, takes away their access or deletes them. |
| `groot settings` | Lists and edits validated settings. |
| `groot tokens --days 7` | Token usage by day, activity and model. Also in Settings → Token Usage. |
| `groot stats` | Weekly use: your questions, voice questions, tokens and typical speed. |
| `groot perf` | Where the time goes, stage by stage, and what would make Groot faster. |
| `groot label-mail` / `groot eval-mail` | Label real mail, then score Groot's triage against you (target 27 of 30). |
| `groot bakeoff <questions.txt>` | Asks the same questions of several models, for grading. |

## Documentation

| Document | What's in it |
| --- | --- |
| [docs/features.md](docs/features.md) | Every feature and setting, with what it does. |
| [docs/architecture.md](docs/architecture.md) | Layers, data flow and the security model in code. |
| [docs/google-setup.md](docs/google-setup.md) | Connecting your calendar and mail through a dedicated Google account. |
| [docs/mail.md](docs/mail.md) | Writing your mail rulebook and checking Groot's triage (`label-mail`, `eval-mail`). |
| [docs/voice.md](docs/voice.md) | The Mac helper: voice, languages and spoken answers. |
| [docs/linux.md](docs/linux.md) | Ubuntu and Raspberry Pi: install, voice, shortcuts and reminders. |
| [docs/always-on.md](docs/always-on.md) | Running on a home server with Docker, briefings, alerts, phone access. |
| [docs/holds.md](docs/holds.md) | Calendar holds, and how a confirmed write works. |
| [docs/made-tools.md](docs/made-tools.md) | The small tools Groot writes for itself: what they can do, and when it asks you. |
| [docs/model-comparison.md](docs/model-comparison.md) | Comparing models on your own questions (`bakeoff`). |
| [docs/performance.md](docs/performance.md) | Where Groot's time goes (`groot perf`), and what to change. |
| [AGENTS.md](AGENTS.md) | Conventions for contributors and coding agents. |

## Development

The [CI workflow](.github/workflows/ci.yml) runs on pull requests and pushes to
`master`. It uses the Python version in `.python-version` and checks that
`uv.lock` matches the project. To reproduce the checks locally, install
`libportaudio2` first on Ubuntu, then run these commands from the repo root.

```sh
uv sync --locked --all-extras
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy
uv run --no-sync pytest -ra
uv build
```

Use `uv run ruff format .` to apply formatting fixes. Tests run on Ubuntu and
macOS without contacting a real model or Google. The macOS job also runs
[`clients/macos/build.sh`](clients/macos/build.sh) and verifies the app signature.
The build script uses ad hoc signing on the hosted runner. No personal signing
certificate or API keys are needed.

## Contributing

Issues and pull requests are welcome. Before opening a PR:

- Read [AGENTS.md](AGENTS.md) and [docs/architecture.md](docs/architecture.md).
  A new capability is a new MCP server plus an entry in
  [`config/servers.toml`](config/servers.toml) with an explicit permission
  level, not an edit to the agent loop.
- Keep the [privacy and safety](#privacy-and-safety) guarantees: nothing goes
  out without your confirmation, Google write scopes only when turned on, no
  content in logs.
- Add tests, and make sure `pytest`, `ruff` and `mypy` pass.

## Security

Groot reads untrusted mail with access to private data, so security reports
matter. Please report vulnerabilities privately through
[GitHub security advisories](https://github.com/rajtoshranjan/groot/security/advisories/new),
not in a public issue.

## License

[MIT](LICENSE)
