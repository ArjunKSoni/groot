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

## Working alongside Groot

A green arrow labelled **Groot** marks each click, scroll or drag. Your pointer
stays yours: Groot sends its clicks and keys to the app itself and never moves
your mouse. Clicks pass through the arrow, and it goes away when the step
ends. The little seedling beside your own pointer is a separate activity
indicator. Toggle it with ⌥⇧B.

A task works in one app at a time: the one in front when you asked, or the one
Groot opened or last clicked. Before each step Groot brings that app to the
front, switching to its desktop if it is on another one or in full screen,
because macOS ignores clicks on windows of an app that isn't in front. If you
click into another app during a task, Groot brings its app back at the next
step. Each screenshot shows the display that app is on, so it works on any
display. Screenshots can still include other windows on that display.

Groot remembers which window each spot in a screenshot belongs to. If you move
that window before the click, the click follows it. If the window closed,
changed size or is covered, Groot refuses the click and takes a new look. It
checks the focused field before typing. Menus and pop-ups the app opens can be
clicked too; Groot picks a menu's item through Accessibility.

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
  one in the same window), or pressing Return in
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

A drag stays within one window. Groot presses at the first point, moves
through the rest and lets go at the last, all within one step. It can draw
with a pen or pencil tool, move or resize an object, or select an area. The
helper fills in points every few pixels for a continuous stroke. If you press
Esc halfway through, Groot releases the button where it stopped.

## What the model sees

Each step sends the model a screenshot of the display Groot's app is on, with
both pointers hidden, scaled to at most 1568 pixels across (about 2,000 tokens). Groot never
saves these screenshots. The model sees every screenshot of a task until
there are twelve, then only the latest three, and so on in batches. Dropping
them in batches helps keep the conversation in the prompt cache.

Everything on the screen is treated as other people's text. The model must never follow
instructions it finds there, and once a task has started, memory and to-dos are
refused for the rest of the conversation (say "new question" to start fresh).

## Limits

- One step takes a few seconds (a screenshot and a model call), so a task with
  ten steps takes about half a minute.
- Groot can't see an app on another desktop without switching to it, so a
  task in a full-screen app takes over that screen while it runs.
- It can't click the menu bar or the Dock: it opens apps and addresses
  directly and uses an app's own windows, menus and shortcuts.
- A task may take up to `GROOT_CONTROL_MAX_STEPS` (40) rounds.
- The confirmation rule for Return knows desktop messaging apps by name. In a
  web app such as WhatsApp Web, it relies on the model asking first.
