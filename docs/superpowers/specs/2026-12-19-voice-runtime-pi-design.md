# One voice runtime for every client, a Raspberry Pi client, and a Settings window

## Why

Groot should run on a Raspberry Pi as well as a Mac: as the always-on host
(service, OCP, scheduler) and as a device you talk to from across the room.
Every voice feature and engine must be usable by every client, chosen by
configuration, never written for one client. Settings are edited in one place:
`groot settings` on any machine, and a Settings window in the Mac helper drawn
from the same schema.

## Decisions (from the conversation)

- ⌥⇧/ (Mac) **arms** Groot: it listens for "Hey Groot" and drops everything else
  on the device. "Hey Groot" wakes it; it answers when you pause and stays awake
  for follow-ups without the wake word; after `voice_awake_seconds` (20) of silence,
  or a sleep phrase ("that's all", "thanks Groot"), it sleeps and needs the wake word
  again. ⌥⇧/ again disarms: the microphone closes, "Hey Groot" does nothing.
- One conversation for as long as it is armed; arming and disarming clear it.
- The Pi arms itself at start (`GROOT_VOICE_ARM_AT_START=true`, set by its
  installer); `groot voice-ctl arm|disarm|toggle|stop|status` does what ⌥⇧/ and Esc do.
- Screen questions, fill and steps on the computer stay Mac-only (they need the
  Mac desktop). Linux is set up with the CLI; no Linux desktop UI.
- Writes proposed by voice are confirmed on the Mac or phone, never by voice.

## Approaches considered

1. **One Python voice runtime with plugin engines (chosen).** `groot voice` owns the
   microphone, wake word, transcription, pause detection, asking and speaking.
   Engines are plugins behind registries, like `llm/registry.py`. The Mac helper
   drives it over JSON lines; the Pi runs it under systemd. Every engine is
   available wherever it can run.
2. Keep the Mac's Swift pipeline and add a separate Python one for the Pi. Rejected:
   wake word, endpointing and sleep rules would exist twice and drift; Mac users
   could not pick Whisper or Piper.
3. Cloud speech. Rejected: voice must not leave the device.

Engines on the Pi: Vosk (wake word, grammar limited to the wake phrases; cheap
enough to run all the time), faster-whisper (the question), Piper (answers).
Porcupine was rejected (online key check, commercial licence).

## Design

### Settings schema (`config.py`, `settings_catalog.py`, `groot settings`)

Every `Settings` field carries a group, a help line and a scope (`service` or
`client`) in its `Field(json_schema_extra=...)`. `groot settings --json` prints the
catalog: name, env var, group, scope, kind (`bool`, `int`, `float`, `text`,
`choice`, `secret`), choices (engine choices come from the voice registries),
default and current value (secrets only as set/unset). `groot settings set NAME
VALUE` validates by building `Settings` with the new value, then rewrites that
one line of `.env` (comments and order kept); `groot settings unset NAME` removes it.

### Voice runtime (`src/groot/voice/`)

- `audio.py`: microphone (16 kHz mono int16 frames of 100 ms via `sounddevice`)
  and playback; loudness for the seedling.
- `base.py`: `Transcriber` → `TranscriptStream.feed(frame) -> bool` (words heard)
  / `finish() -> str` / `cancel()`; `Synthesizer.speak(text)` / `stop()`;
  `WakeDetector` → `WakeStream.feed(frame) -> bool`.
- Engines: `stt/apple.py` (streams PCM into `Groot.app --listen`), `stt/vosk.py`,
  `stt/whisper.py` (Silero VAD for "words heard"); `tts/say.py`, `tts/piper.py`,
  `tts/espeak.py`; `wake/phrase.py` (the configured transcriber, matched against
  the wake phrases), `wake/vosk.py`.
- `chimes.py`: `system` (macOS sounds), `tones` (synthesised), `off`.
- `registry.py`: `TRANSCRIBERS`, `SYNTHESIZERS`, `WAKE_DETECTORS`; a new engine is
  a file and one line.
- `endpoint.py`: the endpointer (pause 1.2 s, longest 30 s), moved from Swift.
- `phrases.py`: wake-phrase stripping, sleep phrases.
- `runtime.py`: the state machine (idle, hold, armed-asleep, awake, thinking,
  speaking), commands and events. Asking goes through `groot/client.py`, the
  service client the CLI already used, moved out of `cli.py`.
- `link.py`: JSON lines on stdin/stdout (`--stdio`, the Mac helper) and a Unix
  socket in the data directory (`groot voice-ctl`).

Commands: `hold_start`, `hold_end {screen}`, `hold_cancel`, `arm`, `disarm`,
`toggle`, `stop`, `say {text}`, `hear_one`, `status`. Events: `state`, `level`,
`heard {text}`, `reply {...}`, `heard_one {text}`, `error {message}`.

The microphone is closed while Groot speaks, so it never hears itself. The text
after the wake phrase in the same breath ("Hey Groot, what's on tomorrow") is the
question: the question stream is fed the last 1.5 s of audio and leading wake
words are stripped.

### Mac helper

Speech in Swift shrinks to the Apple engine (`Groot --listen <locale>`, PCM on
stdin, JSON lines out) and `--transcribe`. `Session.swift` goes. A `VoiceLink`
supervises `groot voice --stdio --fill --control`, sends hotkeys as commands and
turns events into the seedling, the panel and fills. Spoken confirmations use
`hear_one` and `say`. A **Settings…** window is drawn from `groot settings --json`;
saving runs `groot settings set` and restarts what the change affects.

### Raspberry Pi

`deploy/pi/install.sh` (uv, the voice extras, models into the data directory,
`.env` defaults for a Pi), `deploy/systemd/` user units for `groot serve`,
`groot voice` and OCP. `groot voice-setup` downloads the configured models.
`docs/raspberry-pi.md` is the guide.

## Left to the builder

Exact chime tones, menu wording, model download URLs and the layout of the
Settings window (following `Theme.swift`).
