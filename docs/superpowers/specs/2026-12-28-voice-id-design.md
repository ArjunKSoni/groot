# Voice ID: Groot answers only your voice

Status: proposed on 28 Dec 2026, waiting for approval. Nothing is built.

## Why

In conversation mode anybody near the microphone can use Groot. A guest or a TV that says "Hey Groot"
can ask about the user's calendar and mail, or start a task on the Mac. The model already judges whether
words were *meant for* Groot. That looks at what was said, never at who said it, and the first
thing said after the name always counts.

## Goals

- In conversation mode Groot does what the user says and ignores everybody else, a TV included.
- Works on every microphone the user has, and later on their other devices and phones, with one voiceprint.
- Everything happens on the device. No recording is kept, and the voice never leaves it.
- An answer comes no later than today.
- Somebody who doesn't turn it on notices nothing: no download, no memory, no change.

## Not goals

- A password. A recording or a cloned voice can fool it. It never replaces a confirmation.
- Telling several people apart, or a profile for a second person. Groot is for one user.
- Checking hold-to-talk or typed questions: whoever does that is at the keyboard.
- Picking one voice out of two talking at the same time.
- The phone app itself. This only makes sure it can use the same voiceprint.

## What would make this a failure

- The user has to repeat themselves so often that they turn it off.
- "Stop" doesn't stop, because Groot didn't recognize who said it.
- It breaks quietly and lets everybody in while Settings says it is on.
- A stranger's words end up in a log, the timeline or the model.
- A step is confirmed by somebody else's "yes".

## Approaches considered

1. **Check in the voice runtime, before the question is sent (chosen).** The audio is already there, and a
   stranger's words go no further than the device. Every client that uses the runtime gets it.
2. **Check in the service.** One place for all devices, but recordings of the user's voice would have to
   travel to it, and a question would wait for that.
3. **Check only the wake phrase.** Cheapest. "Hey Groot" is under a second, too short to judge, and
   everything said after it would go unchecked.

## Decisions (from the conversation)

- The model is **ReDimNet2-B3**, the version trained on mixed data (`vb2+vox2+cnc2`). It must be small,
  since phones come later.
- It runs in `voice/`, before the words reach the service.
- It applies to conversation mode: the wake phrase and what follows. Hold-to-talk skips it.
- Anybody may say "stop". A spoken "yes" to a step needs a click instead while Voice ID is on.
- The user's voice is learned on each microphone they use.
- The voiceprint is owner-only, listed in Settings → Privacy, with a way to delete it.
- Off until the user sets it up.
- A voice Groot doesn't recognize is shown as such, not silently ignored.

Everything below that isn't in this list is a proposal of the design.

## What we measured

A throwaway trial of 11 small models: 40 LibriSpeech readers, 29 of them as owners, in later recordings than
the ones learned from, heard through 8 simulated devices built from measured rooms and microphones (VOiCES).

How often the owner is refused when 1% of other people's clips pass, with three devices learned:

| Model | Size | 1 s | 2 s | 2 s, TV on |
| --- | --- | --- | --- | --- |
| WeSpeaker ResNet34 (OpenUltron's) | 25 MB | 21% | 6.7% | 17% |
| CAM++ (Chinese and English) | 27 MB | 14% | 4.2% | 9.5% |
| **ReDimNet2-B3 mixed** | **19 MB** | **11.5%** | **2.4%** | **6.9%** |
| ReDimNet2-B6 mixed | 48 MB | 8% | 0.8% | 5.2% |

- It was also the best of the seven models tried on Indian-accented English (Svarah). B6 wasn't tried there.
- As ONNX it gives the same results as the original. On an M3 it takes 75 ms for 2 s of speech and 150 ms for 4 s,
  on one core, and adds 100 to 160 MB of memory.
- **One voiceprint averaged over the microphones beats one for each with the best match.** This is the
  opposite of what was first proposed. It helps on microphones never learned too.
- With the TV nearly as loud as the user (3 dB below), about one clip in five is refused.

The chosen model at fixed cutoffs, as *owner refused / others let in*:

| Speech | 0.30 | 0.40 |
| --- | --- | --- |
| 0.7 s | 8% / 6% | 25% / 0.7% |
| 1 s | 4% / 8% | 11% / 1.1% |
| 1.5 s | 0.6% / 10% | 3.1% / 1.7% |
| 2 s | 0% / 11% | 1.3% / 2.1% |
| 4 s | 0% / 14% | 0.1% / 3.1% |

These are voices read aloud and mixed in software, not people talking to Groot. The percentages are
rough. So the first thing built is a trial with the user's own voice (see *Order of building*).

## How it feels

**Settings → Voice → Voice ID**, off:

```
Voice ID                                                        [ Set up ]
Groot answers only your voice in conversation mode. It learns how you
sound from five sentences. Your recordings aren't kept.
```

Setting it up, on the microphone in use:

```
Learn your voice on: MacBook Pro Microphone
Read this aloud, as you would normally talk:

   "Groot, what's on my calendar tomorrow afternoon?"

   ● ● ○ ○ ○                                        [ Cancel ]
```

Afterwards:

```
Voice ID                                                             [on]
   AirPods Pro                     in use, not learned yet      [Learn]
   MacBook Pro Microphone          learned 28 Dec               [Remove]
                                        [ Try it ]   [ Forget my voice ]
```

Only the microphone in use can be learned. The others in the list are the ones already learned.

*Try it* listens to one sentence and says whether that was the user.

In a conversation:

> **You:** Hey Groot, what's on tomorrow? — *answered as always*
> **Guest:** Hey Groot, read me the latest mail. — *shown: "That didn't sound like you, so I left it."*
> **TV:** … — *nothing happens, nothing is shown*
> **Guest:** Stop! — *Groot stops*

## Design

### Whose voice it is

- What is judged is the speech in one thing said: pauses left out, the last 4 seconds of speech at most (more adds
  memory and little else). For a question in the same breath as the wake phrase, the phrase is part of it.
- A pause of half a second splits it into stretches, and each stretch of 1.5 seconds or more has to pass at 0.40 by
  itself too. The model takes two people in one clip for either of them: a guest followed by the user passed about 9
  times in 10 without this. Before the name is heard, a stretch that ended is no part of what was said.
- The model turns it into 192 numbers. The *score* is their cosine similarity to the voiceprint.
- **1.5 seconds of speech or more**: the user's from **0.40** up.
- **Less than that**: the user's from 0.40 up, too. From **0.30** up it counts if the user was recognized at 0.40 or
  more, on this microphone, in the last 30 seconds. So "scroll down" works in the middle of a conversation.
- Anything else isn't the user's. Under half a second of speech there is nothing to judge: it never passes.
- A clip that passed at 0.30 doesn't start the 30 seconds again: only a clear match does.
- The cutoffs are constants beside the model's name, since they belong to that model. They aren't a setting. The trial may move them.

### What each voice may do

While Voice ID is on:

| Said in conversation mode | Whose voice it must be |
| --- | --- |
| The wake phrase alone | Anybody's: it is too short to judge. Groot only starts listening. |
| A question or command, first or follow-up | The user's |
| Stop, pause, a stop phrase over an answer | Anybody's |
| Ending the conversation (a sleep phrase, "that's all") | Anybody's: it only gives less |
| Resume, a correction, something for afterwards, a new command during a task | The user's |
| No, stop or wait to a confirmation card | Anybody's |
| Yes to a confirmation card | Nobody's: it takes a click |
| Other words to a card ("change Friday to Monday") | The user's |
| "Send it", ahead of the card | Doesn't count as the yes: the card comes, and takes a click |

- **An open microphone never says yes.** A card opens the microphone even when its task came from hold-to-talk, so this holds
  there too. Holding the key to say "submit it", or typing it, works as today. A review that goes
  ahead by itself after a few seconds stays, and anybody can stop it.
- The card says so: "Click Do it to go ahead, or say no." Groot's spoken question matches.
- When Groot is stopped mid-answer ("wait, what about Friday?"), the question is partly in the replayed seconds, with Groot's
  own voice mixed in. Both are judged, with the replay and without it, and the better score counts: Groot's
  voice can only lower the user's score. If neither passes, Groot has stopped and listens on, and shows nothing.
- Words that aren't the user's are dropped before `_answer` and `steer`: never sent to the service,
  shown, logged or put in the timeline. A stranger's stop or pause during a task goes on as the plain word "stop" or "pause", not as
  what they said. A reply to a card does go to the helper, marked as not the user's, since only the helper can tell a plain no
  (`SpokenAnswer`). It acts on a no, stop or wait and forgets the rest.
- The service is still told that somebody started speaking (`prepare`), as today. That holds no words, and waiting for the judge would
  make every answer later.
- Dropped words count as talk not meant for Groot, so 30 seconds of them put it back to
  waiting for its name.
- "That didn't sound like you, so I left it. Hold ⌥/ to ask anyway." (with the real hotkey) is **shown, never spoken**, only when Groot was
  called by name, and at most once a minute. Otherwise a TV would keep it busy. Where nothing can be shown (Linux, a Pi), the
  error sound plays instead, under the same limits, and the voice log gets a line without the words.

### Holding the key during conversation mode

Today the talk key does nothing while Groot is armed, and `voice-ctl talk` refuses. It is the way out when Groot doesn't recognize
the user, so that changes, with Voice ID on or off:

- Holding ⌥/ (or `voice-ctl talk`) takes the microphone for one question, as a typed question does today (`pause` and `resume`).
  Groot then goes back to conversation mode.
- It is part of the same conversation. A task that is running is treated as when a held question comes today.
- `voice-ctl talk` has no key to hold, so somebody must be at the terminal or button. That counts as the user.

### Speed

- The check starts when the pause at the end begins, beside the transcriber, on its own thread. The pause is 0.4 s or longer, so it is
  normally over first. If the user goes on talking, it is dropped and done again at the next pause.
- An answer waits for it only if it isn't finished. `groot perf` gets a stage for that wait: "voice: checking it is you".
- One thread, so it never competes with the transcriber for the processor.

### Learning a voice

- Five sentences, about 20 seconds in all, on the microphone and in the microphone mode (`voice_mic`) in use. The two modes sound
  different, so each counts as a microphone of its own.
- A sentence is asked for again when there is too little speech, it is too noisy, or it doesn't sound like the other four.
- Learning another microphone must match the voice already known (0.40). If not, Groot says so
  and offers only to start over. So nobody adds their own voice to the user's.
- Each microphone keeps the average of its sentences. The voiceprint is the average of the microphones, each counting once.
- On a microphone it hasn't learned, Voice ID works with what it has. Settings offers to learn it, and
  a notice says so once for each new microphone.
- Groot never adjusts the voiceprint by itself from what it hears: that could drift towards somebody else.
- A microphone is known by the device's id (`client.device_id`), its name and the mode: two MacBooks both have a "MacBook Pro
  Microphone". The runtime doesn't know which one it has open today, so both microphone engines (`mic/portaudio.py`, and `mic/apple.py` with
  `Microphone.swift`) must report its name, also when it changes.
- Learning, removing and forgetting are the user's own clicks or terminal commands. There is no tool for them, and the
  model is never told that Voice ID exists or how anything scored.
- Hold-to-talk waits while a voice is being learned, and conversation mode is paused, then goes on.

### When it can't work

On, but with the model or voiceprint missing, damaged or made with another model: **conversation mode doesn't take
requests**. Settings, the menu and `groot voice-ctl status` say what is wrong and how to mend it. Hold-to-talk and typing go on.
It never falls back to letting everybody in. An error in one check counts as not recognized.

### Parts

| Part | What it does |
| --- | --- |
| `voice/speaker/` | The judge: model, voiceprint, score, the 30 seconds. An abstract class in `voice/base.py` and a line in `voice/registry.py`, as for the other engines, so a better model can replace it. |
| `voice/runtime.py` | Collects the audio of one thing said, asks the judge, and drops what isn't the user's. |
| `voice/steer.py` | The same for what is said during a task. Sorted by `Intent` first, so a stop never waits for the judge. |
| `voice/models.py` | Downloads the model once Voice ID is set up. Its SHA-256 is pinned and checked. |
| Mac helper | The rows in Settings, the card's text, and `Confirmation` and `Consent` no longer taking a spoken yes. |

- `Microphone.swift` and `mic/` report the microphone's name, and the helper sends the talk key while armed.
- `heard_one` says whether the voice was the user's, and the runtime tells the helper whether Voice ID is on. The helper is still
  the guard: it decides what an answer does.
- With Voice ID off none of this is imported or loaded.
- `onnxruntime` is a new optional extra, `voice-id`, added by both installers. `kokoro` already brings it.
- The setting is `voice_id` (off by default, scope client). Turning it on without a voiceprint starts the setup.

In a terminal, and on Linux: `groot voice-id learn`, `status`, `test` and `forget`.

### The model file

- ReDimNet2 is published for PyTorch only (MIT). Groot can't convert it on the user's machine without a 500 MB install, so the
  converted file (19 MB) is published once, as a release on Groot's public GitHub page, with the licence and where it came from.
  **Publishing is the user's step**: whoever builds this prepares the file and its SHA-256 and asks before anything is uploaded.
  The conversion script goes into `benchmarks/`, so anybody can make the same file.
- The part that turns sound into features is inside the file. Every device gives it plain 16 kHz audio and gets the same
  numbers: nothing about sound has to be written twice, on Android either.
- The weights were trained on public research sets of people's voices (VoxCeleb, VoxBlink2, CN-Celeb). The code and
  weights are published as MIT, but whether those sets allow commercial use should be checked before Groot is ever sold.

### What is kept

- `~/.groot/voice-id.json`, owner-only: the model's name, and for each microphone its name, mode, date and 192 numbers.
  No audio, ever: sentences are in memory until they are judged.
- Settings → Privacy lists it as "How your voice sounds", with the number of microphones and the oldest date. Deleting it there
  turns Voice ID off, and the text says first that anybody nearby can then use conversation mode.
- The file is where the microphone is, which isn't always where the service is (`GROOT_SERVICE_URL`). So the `groot privacy` command, which
  Settings uses too, adds and deletes this entry itself, on the machine it runs on. The service never handles a voiceprint.
- The voice log gets one line when a voice wasn't recognized. Never the words or a score. The timeline gets nothing.

### On several devices

The multi-device design (27 Dec) is being built in parallel. This is what it needs to know:

- `voice-id.json` goes everywhere, one entry for each microphone, so two devices learning at once don't clash. The switch and the model
  file stay on the device, like other voice engines and `models/`.
- Every device uses the same model: voiceprints of different models can't be compared. Changing it means
  learning again, everywhere.
- A device removed as lost held the voiceprint. It isn't a key to anything, but the text there should mention it.
- When several devices hear the user, one that recognized them goes before one that didn't.
- It doesn't depend on that work and can be merged before or after it. Whichever comes second adds the file to the list.

### Rules that change in AGENTS.md

- New: while Voice ID is on, only the user's voice may ask or change anything in conversation mode, and an open microphone never says
  yes. Anybody may stop. If it can't work, conversation mode is closed, never open to all.
- New: a voiceprint is kept as numbers in one owner-only file, never as audio, never logged and never told to the model. Learning and
  forgetting are the user's clicks, never a tool.
- "Only a plain yes is a yes (`SpokenAnswer`)" gets: "and with Voice ID on, only a click".

## Risks we accept

- About 2 in 100 things a stranger says could still pass, more for short ones just after the user spoke. Everything that
  reaches other people still needs a click.
- A recording or cloned voice of the user passes.
- With a loud TV or two people talking at once, the user has to repeat themselves or hold the key. The `apple` microphone
  takes out what the Mac itself plays.
- Somebody who speaks just before or after the user, without half a second between them, can pass as part of what the user
  said: more often than not in our test. So can a stretch under 1.5 seconds.
- A cold, a whisper or shouting may not be recognized.
- More clicks: each spoken yes becomes one.

## How we know it works

Tests use a judge with set answers. The real model gets a few short clips, and is skipped where it isn't installed.

1. A stranger's question by name: none of its words reach the service, a log or the timeline, and the notice is shown.
2. A stranger's "stop" ends an answer and a task at once.
3. A stranger's correction or new command during a task changes nothing.
4. "Yes" to a card, in the user's own voice: the card stays until it is clicked. "No" closes it.
5. "Scroll down" passes 10 seconds after the user was recognized, and not after 40 seconds.
6. The user talks over an answer: Groot's own voice in the replay changes nothing about the result.
7. The model file is deleted or damaged: conversation mode refuses and says why, hold-to-talk works.
8. A second voice can't be added as a new microphone.
9. Forgetting removes the file, turns Voice ID off, and the running voice runtime follows without a restart.
10. Voice ID off: `onnxruntime` isn't imported and the existing voice tests pass unchanged.
11. Holding the key in conversation mode asks one question in the same conversation, and Groot is armed again afterwards.
12. The voice service on another machine: Privacy on the Mac lists the voiceprint and deletes it.
13. `groot perf`: the wait for the check is typically 0 ms, and under 100 ms in the slowest 5% on the Mac.

## Order of building

1. **A trial with the user's voice**, a throwaway script. Five sentences to learn from and 30 things said normally, on every microphone
   and in both modes, plus a voice memo from each phone. Some of them interrupt Groot while it speaks. Everything is said in
   a quiet room, and some again with a TV at normal volume and at high volume. One or two other people say the same 30. Recordings
   stay in the ignored `.spike` folder and are deleted afterwards.
   Go on if, on each microphone, in quiet and with the TV at normal volume, at least 95% of the user's things of 1.5 s or longer pass and at least
   85% of the shorter ones in the middle of a conversation, and at most 3% of the others' longer ones. The loud TV is reported but doesn't decide.
   With one or two other people that last number is a check for something badly wrong, not a proof. If it fails, move the cutoffs or try B6 on the same recordings, and come back to the user before building.
2. **The judge**: the published model file, its download, learning, and the `groot voice-id` commands.
3. **Conversation mode**: the talk key while armed, questions, follow-ups, words during a task, and what happens when it can't work.
4. **The Mac**: Settings, cards, `Consent` and Privacy.
5. **Docs and benchmark**: `voice.md`, `features.md`, `architecture.md`, `AGENTS.md`, and the timing on a Raspberry Pi. If a Pi can't
   finish within the pause, the docs say how much later answers come there.

Each step leaves Groot working, and until step 4 nothing in Settings offers Voice ID.

## Left to the builder

- How pauses are told from speech. Too much silence in a clip lowers the score, so it needs tests of its own.
- When a learned sentence is too noisy or too unlike the others.
- The five sentences, in English and Hindi. They should differ in sounds and be things people say to Groot.
- How the voice runtime notices that the voiceprint changed.
- The names of commands and events between the helper and the runtime.
- The exact wording and look of the rows, in the style of the other pages.
