# Voice ID trial

This is the personal trial in the [design](superpowers/specs/2026-12-28-voice-id-design.md).
It runs separately from [Groot's Voice ID setting](voice.md#voice-id).
Unlike the live feature, this research trial saves clips until you delete them.
Turn off conversation mode on nearby devices before starting. Get the other
speakers' agreement to record them.

## Run the trial

Use Terminal in the Voice ID worktree. With the local model and Mac helper
already built, start with one microphone.

```sh
.venv/bin/python -m benchmarks.voice_trial record laptop
```

Choose the microphone by number. Use the same label and input when resuming.
For a second microphone, repeat with a different label such as `headset`.
The default on a Mac runs PortAudio and Apple voice processing in turn.
Use `--mode portaudio` or `--mode apple` to split the work across sittings.
Use `--hindi` for Hindi enrollment prompts, or `--second-guest` to include a
second guest. On Linux the trial uses PortAudio and needs eSpeak for interruptions.

1. Read five enrollment sentences in a quiet room. Speak as you normally would.
2. You and a guest each say 30 things in quiet and again with the TV at normal
   volume. For the last three, speak over the sample answer. A smaller set
   repeats with the TV loud.
3. Press Enter when ready, speak at the cue and press Enter when finished.
   Press Enter to keep the clip, or type `r` and press Enter to redo it.
   Ctrl-C pauses. Run the same command to continue from the next unsaved clip.
4. For each phone, record one short voice memo separately and provide its
   local path below. Leave off `--memo` to score just the microphones.

```sh
.venv/bin/python -m benchmarks.voice_trial report --memo /path/to/phone.m4a
```

Each microphone and mode contributes equally to a single voiceprint in memory.
The report scores all the clips again after a new microphone is added. It
measures single-core model time. See [simulated results](../benchmarks/results/voice-id-trial.md) for context.

## Read the results

For **each** input and mode, both quiet and normal TV should pass.

| Group | Goal |
| --- | --- |
| Your voice, at least 1.5 seconds of speech | At least 95% accepted |
| Your voice, shorter requests | At least 85% accepted |
| Guest, at least 1.5 seconds of speech | At most 3% accepted |

The trial removes pauses and uses up to the last four seconds of speech.
The cutoff is 0.40. Requests under 1.5 seconds can pass at 0.30 for 30 seconds
after a clear match on that input. Under half a second always fails.
To replay a conversation, the trial leaves a second between recorded clips,
excluding the time spent at the prompts. Each speaker and room starts fresh.
Interruptions are scored both with and without the first 1.5 seconds of playback.
Phone memos start fresh. Loud TV and phone memos are informational.

If any required row fails, keep the clips locally for retesting. Share only
the aggregate report. The guest sample can reveal obvious problems but is too
small to establish a reliable false acceptance rate.

## Delete the recordings

The trial keeps raw mono PCM in the ignored `.spike/voice-trial/` folder for
replay. Files are owner-only. No audio is sent to Groot. After evaluating the
trial, delete its recordings with the following command. It asks before deleting
and leaves the release bundle, research clips and original phone memos alone.

```sh
.venv/bin/python -m benchmarks.voice_trial clear
```

## Rebuild on a fresh checkout

Run `uv sync --locked --all-extras` and, on a Mac, `clients/macos/build.sh`.
The trial uses the development environment's NumPy, PyAV and ONNX Runtime.
Only the export needs PyTorch. Use a separate Python 3.13 environment with
PyTorch 2.16.0, torchaudio 2.11.1, SciPy, NumPy 2.5.5, ONNX 1.24.0 and
ONNX Runtime 1.32.0. Use the
[PalabraAI source revision](https://github.com/PalabraAI/redimnet2/tree/c5bbe0b76e37df698c403f8844e41304ceab6307)
and the [mixed B3 checkpoint](https://github.com/PalabraAI/redimnet2/releases/download/v1.0.0/b3-vb2+vox2+cnc2_v0-lm.pt).

```sh
.spike/.venv/bin/python benchmarks/export_voice_id.py \
  .spike/repos/redimnet2 .spike/models/b3-vb2+vox2+cnc2_v0-lm.pt \
  .spike/voice-id-release
(cd .spike/voice-id-release && shasum -a 256 -c SHA256SUMS)
```

The exporter checks the checkpoint, compares the ONNX graph with PyTorch at
four input lengths and writes the model, source details, MIT licence and checksum.
The trial requires SHA-256
`ca85cd592e06d92d5910bece4f02e92bb5be23f20cc73d6b6b6c29c146c7bf30`.
Publishing is a separate owner decision. Nothing in these commands uploads files.

## Local release and timing

Enrollment first checks the installed model under the client data directory's
`models/` folder. It can install the pinned bundle from `.spike/voice-id-release`
in this worktree or download it from the proposed `voice-id-v1` GitHub release
once the owner publishes the bundle. For an offline machine, place the verified
`redimnet2-b3-mix.onnx` in `~/.groot/models/` before enrollment.

For a timing check on a Mac or Raspberry Pi, use the command below. It uses
synthetic audio and a temporary profile. It measures only the remaining wait
after a 400 ms pause, in a silent room and in one with a steady noise. Use `groot perf` to see waits in actual requests.

```sh
.venv/bin/python -m benchmarks.voice_id_latency ~/.groot/models/redimnet2-b3-mix.onnx
```

On the development Mac, two runs of 20 checks per input length gave median
waits of 0.1–0.2 ms. The 95th percentile was at most 0.4 ms for 1, 2 and 4 seconds
of audio and for a simulated interruption. Raspberry Pi timing is unmeasured.
