# Run Groot on a Raspberry Pi

Use 64-bit Raspberry Pi OS, a microphone and a speaker. Run the installer
as the user who will talk to Groot. It sets up systemd user services and
starts listening for “Groot” or “Hey Groot” unless you explicitly set
`GROOT_VOICE_ARM_AT_START=false`. Raw audio stays on the Pi. After wake-up,
the recognized question goes to the same service as a typed request.

## Install

From the repository root, install the operating system packages once.

```sh
sudo apt update
sudo apt install python3-venv libportaudio2 libgomp1
```

Choose the Pi's role before running the installer.

- **Assistant host and voice client.** A fresh install creates a private
  `.env` using the system time zone, fixture data and an enabled scheduler.
  Configure your [model](../README.md#quick-start) on this machine. For
  Claude through OCP, follow [OCP setup](ocp.md) and select
  `openai_compatible` with the local OCP URL. The installer enables the
  proxy unit for this configuration. For ChatGPT, sign in on the host using
  `.venv/bin/groot chatgpt-login`. A sign-in that opens a browser needs access
  to the host's loopback callback. The systemd user session must have any
  credentials your provider expects in its environment.
- **Voice client for another host.** Copy `.env.example` to `.env` and set
  `GROOT_SERVICE_URL` to your host's private HTTPS address. Follow the
  [remote client instructions](always-on.md) to put its API token in
  `~/.groot/api-token` with mode 600 in a directory with mode 700. The Pi
  runs only the voice unit. Keep scheduling on one host.

```sh
deploy/pi/install.sh
.venv/bin/groot voice-ctl status
```

The script uses your installed uv or bootstraps it in a private virtual
environment. It syncs the locked voice extras, downloads the configured
models to the data directory and installs the units under your systemd user
configuration. It preserves existing settings, including a disabled
scheduler. Review `.venv/bin/groot settings` before enabling jobs on an
existing installation. Set up [Google](google-setup.md) and
[notifications](always-on.md) when you want real calendar and mail data.
For service at boot without logging in, enable lingering for this account
with `loginctl enable-linger "$USER"` and check audio access after reboot.

## Test it

Say “Hey Groot, what's on tomorrow?” and then “And Friday?” Pause for a
reply each time. Say “thanks Groot” to sleep. Say the wake phrase to resume.
The Pi can propose a write. Review it on your Mac or phone. Screen sharing,
typing into a field and controlling apps require the Mac helper.

```sh
.venv/bin/groot voice-ctl disarm
.venv/bin/groot voice-devices
.venv/bin/groot settings set voice_input_device 2  # use your device index
systemctl --user restart groot-voice.service
.venv/bin/groot voice-ctl arm
.venv/bin/groot voice-ctl stop    # interrupt the current answer
.venv/bin/groot voice-ctl toggle
```

The defaults are Vosk for wake detection, faster-whisper for transcription,
Piper for answers and synthesized chimes. If a model doesn't know a complete
wake phrase, add a phrase it recognizes in `voice_wake_phrases` or use
`voice_wake=phrase`. For a smaller model, set `voice_whisper_model` to
`tiny`. After changing a model choice, restart the voice unit: it downloads
the new model first and logs its progress in its journal. See [voice settings](voice.md#settings-and-engines).

## Manage the services

```sh
systemctl --user status groot.service groot-voice.service
journalctl --user -u groot-voice.service -n 40
systemctl --user restart groot.service
systemctl --user disable --now groot-voice.service
```

The optional proxy unit is `groot-ocp.service`. Disable units you no longer
use when switching roles. Rerun the installer if you move the checkout
or change where Node or Claude Code is installed. If a unit fails at startup,
stop it and run the corresponding `.venv/bin/groot serve` or
`.venv/bin/groot voice` command in your terminal to check the setup.
