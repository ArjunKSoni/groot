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

## Several displays

With more than one display, every screenshot tells the model which one it
shows, such as "display 2 of 2 (DELL U2720Q)". Displays are numbered the same
way every time: the main display is 1, the others follow left to right. The
model can:

- **Look at another display** (`screenshot` with `display`), then click, drag
  or scroll there. Screenshots follow the task's app again once a step picks one.
- **Move the task's window to another display** (`move_window`), by number or
  to the next one. The window is centred there and shrunk to fit. A full-screen
  window can't be moved.

So "move Chrome to my other monitor" or "on my second screen, click Reply" work
as tasks. If a display is unplugged or changes resolution after a screenshot,
Groot refuses the next click on it and takes a new look.

## Waiting for the screen

After each step Groot waits only until the screen has answered, instead of a
fixed time. Just before the step it takes a small gray picture of the
display, then looks again every few hundredths of a second:

| Step | Done when | Nothing changed after | At most |
| --- | --- | --- | --- |
| click, key, typing, scroll, drag, moving a window | the screen changed, then held still for 0.2 s | 0.8 s | 1.5 s |
| opening an app or a web address | the screen changed, then held still for 0.5 s | 3 s | 4 s |

A small change, such as a checkbox ticking, counts. When nothing changed, the
step's note says "The screen didn't change.", so the model doesn't take a
click that did nothing as done; an instant command says "Nothing changed on
screen." out loud (a scroll at the end of a page, say). Groot's own windows and
off-limits apps are left out of these pictures, which are never stored or sent
anywhere. A video playing on that display keeps the screen moving, so steps
there wait the full time. Without Screen Recording, a step waits a fixed 0.6 s
(2 s to open something).

## Clicking by name

The model clicks in screenshot pixels, and a guess a few pixels off can miss a
small button. So for a labelled button, link, tab or field it also names it
(`click` with `element`, such as "Reply"; `type_text` with `field`, such as
"To" or "Search"). The helper looks for a control with that name in the window
the model aimed at, through Accessibility, and clicks its exact middle: the
nearest one to the point the model gave, an exact name before one that only
contains it, a control before plain text. It never picks a password field or a
control something covers, and the click still goes through the same checks,
including asking you before a Send/Buy/Delete-style button. If no control has
that name, the step fails and the model clicks by position instead. To find
names inside web pages, Groot asks Chrome and Electron apps to expose their
page structure to Accessibility the first time.

The model sees no list of the window's controls: it names what it reads in the
screenshot, so this costs no extra tokens.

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

## Instant commands

Simple navigation runs at once, without asking the model. Say or type exactly
one of these phrases and nothing more:

| Say | Does |
| --- | --- |
| "scroll down" / "scroll up" (add "a little", "a lot" or "3 times") | Scrolls the middle of the app's front window |
| "page down" / "page up" | Presses Page Down or Page Up |
| "scroll to the top" / "scroll to the bottom" | Presses ⌘↑ or ⌘↓ |
| "next tab" / "previous tab" | Presses ⌃⇥ or ⌃⇧⇥ |
| "go back" / "go forward", "reload", "new tab", "tab 3" | Presses ⌘[, ⌘], ⌘R, ⌘T or ⌘3, only when a web browser is in front |
| "move this to the other screen", "move it to the main monitor", "move this window to display 2" | Moves the app's front window to that display |
| "again", "keep going", "a little more" | Repeats the last one within 15 seconds ("a little more" scrolls half as far) |

"Hey Groot", "please" and "can you" around the phrase are fine. Anything more,
such as "scroll down to the comments" or "go back to the inbox", goes to the
model as usual, as does "go back" outside a browser (⌘[ outdents code, ⌘R
replies in Mail). An instant command takes about a second instead of several,
and isn't read aloud: the screen shows it worked. If a step is refused, Groot
says why.

Instant commands go through the same checks as the model's steps: only from
the helper, only while it answers, stopped by Esc, and under the same
`ControlRules`. They never join the conversation, so a follow-up question to
the model starts from what's on screen. Turn them off with
`groot settings set instant_commands false`.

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

- One step takes a few seconds (waiting for the screen, a screenshot and a
  model call), so a task with ten steps takes about half a minute.
- Groot can't see an app on another desktop without switching to it, so a
  task in a full-screen app takes over that screen while it runs.
- It can't click the menu bar or the Dock: it opens apps and addresses
  directly and uses an app's own windows, menus and shortcuts.
- A task may take up to `GROOT_CONTROL_MAX_STEPS` (40) rounds.
- The confirmation rule for Return knows desktop messaging apps by name. In a
  web app such as WhatsApp Web, it relies on the model asking first.
