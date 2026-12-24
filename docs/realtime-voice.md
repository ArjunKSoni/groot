# Realtime voice trial: Gemini Live

A one-turn trial of native speech to speech. `groot voice --realtime-wav PATH`
sends a recorded question to Gemini Live (`models/gemini-live-1`), plays the
spoken answer as it arrives and prints how long it took. It is a measurement,
not a voice path: plain `groot voice` and the Mac helper are unchanged.

## Run it

```sh
uv sync --extra voice                 # the speakers (sounddevice)
read -rs GEMINI_API_KEY && export GEMINI_API_KEY   # not echoed, not in history
ffmpeg -i question.m4a -ar 16000 -ac 1 -c:a pcm_s16le question.wav
# or on a Mac: afconvert -f WAVE -d LEI16@16000 -c 1 question.m4a question.wav
.venv/bin/groot voice --realtime-wav question.wav
```

It prints one line, for example
`realtime: setup 412 ms, first audio 830 ms after input, 2.4 s of audio, total 3204 ms`.
A failure or Ctrl-C exits with 1 and says what happened, with the timings so far:
`groot: realtime trial failed after 15412 ms: Gemini Live sent nothing for 15 s (setup 412 ms, no audio)`.

The answer plays on `GROOT_VOICE_OUTPUT_DEVICE`. `GEMINI_API_KEY` must be in
the environment: Groot's `.env` is not read for it.

**websockets is optional.** It is not a Groot dependency: the development
environment has it through the `vosk` extra; otherwise `uv pip install websockets`
(tested with 17.4, the version `uv.lock` pins).

## What it sends

1. A WebSocket to
   `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent`,
   with the key in the `x-goog-api-key` header, never in the URL.
2. `setup` with the model and `generationConfig.responseModalities: ["AUDIO"]`:
   no tools, no system instruction. It waits for `setupComplete`.
3. The file as `realtimeInput.audio` (`audio/pcm;rate=16000`, base64, 100 ms a
   message, as fast as the socket takes them), then `realtimeInput.audioStreamEnd: true`.
4. It plays `serverContent.modelTurn.parts[].inlineData.data` (24 kHz 16-bit
   PCM) until `turnComplete`. `interrupted` empties what is still waiting to
   play and the trial keeps listening for the rest of the turn.

## Limits

- One question, one answer. No conversation, memory, calendar, mail or screen:
  the model hears only the file. It has no tools; a tool call is never answered.
- Only the file's audio and the key leave the machine, both to Google, under
  your Gemini API terms.
- `--stdio`, `--fill` and `--control` are refused.
- Input: a 16 kHz mono 16-bit PCM WAV of at most 30 s. Answers past 60 s of
  audio stop the trial. Gemini's automatic voice activity detection decides when
  the question ends: if no answer comes, end the file with a second of silence.
- Timeouts: 10 s to connect, 15 s of silence from Gemini (setup, first audio,
  between messages), 90 s for the whole answer.
- Redirects are never followed: websockets would carry the key header to the
  new host. It connects directly, so system proxies are not used.
- Errors are Groot's own words with at most an HTTP status or WebSocket close
  code, never Gemini's message. The key is never logged: websockets' header
  debug log is off for this connection.
- Ctrl-C stops playback and closes the session. Not wired into the Mac helper
  or the voice runtime: no microphone, no barge-in, no wake phrase.
