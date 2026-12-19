# Voice and the Mac helper

Hold a key, ask out loud, let go, hear the answer. No typing, no clicking,
nothing paid, nothing downloaded beyond what macOS already has.

```
hold ⌥ /  →  "tink"  →  "am I free Thursday 3 to 5?"  →  let go: "pop"  →  Groot answers aloud
```

- **Hearing you:** Apple's speech recognizer (the Speech framework on macOS 26), on your Mac. Your voice never leaves the machine; only the recognized text goes to Groot, exactly like a typed question. It takes well under a second and a few MB of memory.
- **Answering:** macOS's built-in `say`.
- **When it listens:** only while you hold the keys, or while a conversation (⌥⇧/, below) is on. A tap shorter than 0.3 s is ignored. Holding again while it is still speaking stops the old answer.

## Set it up

The helper is a menu bar app built from `clients/macos/Sources/`. It needs
macOS 26 and the command line tools for `swiftc`:

```sh
xcode-select --install          # once, if `swiftc` is missing
clients/macos/make-cert.sh      # once: the "Groot Local" signing certificate
clients/macos/build.sh          # builds clients/macos/build/Groot.app
open clients/macos/build/Groot.app
```

The first time you hold ⌥/, macOS asks whether Groot may use the
microphone: allow it. For screen questions (⌥⇧S) and fills, grant
Accessibility and Screen Recording from the helper's menu. Builds signed with
the "Groot Local" certificate keep these permissions; without it each rebuild
is a new ad-hoc signed app and macOS asks again. Turn on **Open at Login** in its menu to start it with
your Mac.

The helper starts the Groot service and, when Groot reaches Claude through
OCP, OCP too, unless they are already running. It restarts either one if it
stops (giving up after three quick failures, shown in its menu), and stops
what it started when you choose **Quit Groot**. Their output goes to
`.groot/logs/serve.log` and `.ocp/ocp.log`. With **Open at Login** on, logging
in to your Mac starts all of it. The helper only runs this repo's
`.venv/bin/groot` and `deploy/ocp/start.sh`; it holds no logic of its own.

Apps opened at login get a bare `PATH`, so `build.sh` records where `node` and
`claude` are. Rebuild after they move (a new nvm Node version, for example).

If another app already owns ⌥/, the helper uses ⌃⌥/; its menu shows
which. ⌥⇧Space opens the Groot panel for a typed question.

## Conversation mode

Press ⌥⇧/ once and just talk. No keys to hold:

```
press ⌥⇧/  →  "glass"  →  "tink"  →  "what's on tomorrow?"  →  pause: "pop"  →  Groot answers
           →  "tink"  →  "move the second one?"  →  pause: "pop"  →  Groot answers  →  …
press ⌥⇧/  →  "bottle": Groot stops listening
```

- **Your turn ends when you pause:** 1.2 seconds with no new words. It goes by the words the recognizer hears, not loudness, so a fan or music without speech doesn't start a turn. A turn longer than 30 seconds ends anyway.
- **One conversation:** every turn follows up on the last, however long you were quiet. It starts fresh after 30 turns, after an answer that didn't finish, or when you say "new question". Starting and ending a session both clear the conversation, so a ⌥/ question afterwards starts fresh.
- **It never hears itself:** the microphone is off from the "pop" until the answer (and any message from the helper) has been spoken, then "tink" says it is listening again. To cut an answer short press Esc: it stops and listens again.
- **What it can do:** the same as a held question: answers, proposals, fills into the focused field and steps on your Mac. A screen capture isn't sent in a session; hold ⌥⇧S after ending it.
- **While it is on**, ⌥/ and ⌥⇧S do nothing, the buddy shows it listening, and the menu has **End Conversation** (or **Start Conversation** when it is off).

Your voice stays on the Mac exactly as with a held question: only the recognized text of each turn goes to Groot.

Check recognition without the microphone:

```sh
say -o clients/macos/build/q.aiff "Am I free on Thursday between three and five?"
clients/macos/build/Groot.app/Contents/MacOS/Groot --transcribe clients/macos/build/q.aiff en-IN
```

## Hindi and voices

Set the language you speak with `GROOT_VOICE_LOCALE` (for example `en-US`,
`en-IN`, or `hi-IN` for Hindi), then quit and reopen the helper. English (India) uses Apple's
newest recognizer. Hindi uses the dictation recognizer, whose model macOS
installs only for languages you enable: add Hindi under System Settings →
Keyboard → Dictation → Languages first.

Answers are spoken in the system voice. For a different one, list them with
`say -v '?'` and set `GROOT_VOICE_TTS_VOICE`, for example `Rishi` (English,
India) or `Lekha` (Hindi). Download more in System Settings → Accessibility →
Spoken Content → System Voice → Manage Voices.
