# Controlling your Mac

Ask Groot to do something on your Mac and it does it while you watch:

- "Open Chrome, go to YouTube and play the new Veritasium video"
- "Open Notes and start a note called Groceries"
- "Draw a cat in Excalidraw" (freehand strokes with the pen tool)
- "Scroll down" or "Pause it", as a follow-up

Hold ⌥/ and say it, or type it in the Groot panel (⌥⇧Space). The panel steps
aside while Groot works, so its clicks land on your apps, and comes back with
the answer. Groot works step by step:
it opens an app or a web address, clicks, drags, types, presses keys and scrolls,
looking at the screen after every step. When it's done it says what it did in
one line ("Playing it in Chrome").

When a spoken task plainly worked and the screen already shows it (music
playing, an app open, full screen toggled), that line appears in the panel
and is not read aloud. Groot still speaks when you asked to be told something,
when the answer holds anything not on screen, when a step failed, was refused
or needed your yes, when the result is partial or unsure, when it asks you
something, and when a write waits for your OK.

## Setting it up

1. Build and start the helper (`clients/macos/build.sh`, then open
   `clients/macos/build/Groot.app`). It starts the service.
2. Grant **Accessibility** (for clicks and keys) and **Screen Recording** (for
   screenshots) from the helper's menu.

The service must run on this Mac. Groot can't control a Mac from the always-on
box: the steps go to the helper over loopback only.

## Staying in charge

- **Esc stops it.** Any step after that is refused, whatever the model wants.
  Holding the talk keys for a new question also stops it.
- **Only while it's answering you.** The helper accepts steps only between
  sending your question and getting the answer. Typed `groot ask` in a terminal
  can't act on the Mac.
- **It asks before anything that counts.** Before clicking a button such as
  Send, Post, Pay, Buy, Place order, Delete or Confirm (or dragging from or onto
  one, such as a file onto Trash), or pressing Return in
  Messages, Mail, Slack, WhatsApp, Telegram, Discord, Teams or Signal, Groot
  says what it's about to do and shows it in the Groot panel with **Do it** /
  **Stop**. This rule lives in
  the helper's code (`ControlRules.swift`), so nothing on a web page can talk
  the model out of it. The model is also told to ask before anything that
  sends, buys, books, deletes or shares, which covers web apps the rule can't
  recognise.
- **Answer by click or by voice.** Once Groot has finished asking, it listens:
  say "yes", "yeah, do it", "go ahead", "send it" or "confirm" to go ahead, or
  "no", "stop" or "cancel" to stop. Clicking the card, saying it, or pressing
  Esc (a no) all work, and whichever comes first answers it and closes the card.
  The microphone listens only while that card is open, so nothing said later
  can answer it or a later card. A no counts however you phrase it and wins over
  a yes in the same reply; a yes counts only in a short reply (up to eight
  words), so someone talking nearby is unlikely to approve anything. Anything
  else is ignored and Groot keeps listening. You don't need to hold ⌥/.
- **Off limits.** Terminals, password managers (Passwords, Keychain Access,
  1Password, Bitwarden and others), System Settings, Activity Monitor and
  Groot itself are never controlled. They're also left out of screenshots, so
  the model never sees them. Password fields are never typed into. Shortcuts
  that log out, lock the screen or force-quit are refused.

## Drawing and dragging

A drag is one stroke: Groot presses at the first point, moves through the rest
and lets go at the last, all within one step. That's how it draws with a pen or
pencil tool, moves or resizes an object, and selects an area. The helper fills
in points every few pixels so a stroke is continuous, and the button is always
released by the end of the step, even if you press Esc halfway (it lets go
right where it is). There's no separate "hold the button down" step, so the
mouse can never be left pressed between steps.

## What the model sees

Each step sends a screenshot of your main display to the model, scaled to at
most 1568 pixels across (about 2,000 tokens). Screenshots aren't saved
anywhere. The model sees every screenshot of a task until there are twelve,
then only the latest three, and so on in batches: dropping them one step at a
time would make every step re-send the whole conversation instead of reading
it from the prompt cache. Everything on the
screen is treated as other people's text: the model is told never to follow
instructions it finds there, and once a task has started, memory and to-dos are
refused for the rest of the conversation (say "new question" to start fresh).

## Limits

- One step takes a few seconds (a screenshot and a model call), so a task with
  ten steps takes about half a minute.
- Main display only.
- A task may take up to `GROOT_CONTROL_MAX_STEPS` (40) rounds.
- The confirmation rule for Return knows desktop messaging apps by name. In a
  web app such as WhatsApp Web, it relies on the model asking first.
