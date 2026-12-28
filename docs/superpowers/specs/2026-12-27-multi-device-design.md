# One Groot on every device

Status: approved on 27 Dec 2026. Phase 1 is built: every computer Groot runs on today, Macs and Linux
machines. How to use it: [devices.md](../../devices.md). Phase 2, the Android app, gets a design of its own.

This document says what was built. Where that is not what was approved, see
[What changed while building](#what-changed-while-building).

This is for everybody who uses Groot, not for one setup. Names such as "Mac" and "Pi" below are examples.

## Why

Groot runs on one machine. When the Mac is asleep, its reminders, briefings and jobs
don't happen. Other machines can point at it (`GROOT_SERVICE_URL`), but then the Mac
loses Mac control and everything depends on that one machine.

The user wants a Jarvis: "same assistant present on every device", and "if user switches
the devices it should not feel like that assistant has changed".

## Goals

- Any mix of devices works: one, two laptops, a laptop and an always-on machine, several of each.
  Nothing in the code or the defaults names a device, or expects one that is always on.
- It works well with no choices made, and each choice below is the user's to change.
- Every device thinks for itself, at the speed Groot has today.
- A conversation started on one device goes on at another.
- Reminders, briefings and timers happen while any one device is up.
- Work runs on several devices at the same time.
- Work a device can't do goes to the best live one that can, or waits for one.
- Set up once: settings, sign-ins, MCP servers and keys reach every device by themselves.
- Adding a device needs a code, and no sign-in to anything Groot uses.

## Not goals

- The Android app and controlling a phone (phase 2, outlined at the end). iPhone.
- Controlling a Mac from another device.
- Several users, or sharing with other people.
- A server that keeps anything. Groot and its data stay on the user's own devices.
- Installing programs on another device. One without Claude Code hands the work over.
- Moving a run that is under way to another device.

## What would make this a failure

- Switching device feels like meeting a new assistant.
- An answer gets slower because another device is slow, asleep or gone.
- The same reminder, email or agent run happens twice in normal use.
- A to-do or fact is lost because two devices changed things at once.
- A lost device keeps its access.
- A device gets a way around the permission checks by asking another one.

## Approaches considered

1. **The master thinks, every device is its hands.** One conversation in one place, the
   smallest change. Work stops when the master dies, and Mac control takes a network trip
   whenever the master is elsewhere. Not chosen: the user wants each device to think for itself.
2. **Every device thinks, a master looks after what must happen once (chosen).** Fast everywhere,
   and work on one device survives another going down. Costs: the live conversation
   and the data have to travel.
3. **No master, everything merges both ways.** The user's first idea. Something must still decide
   who rings a reminder. The rest of it is kept: every device has a full copy, and any two of
   them merge directly.

## Decisions (from the conversation)

- Each device thinks for itself. Everything happens on the device in use when it can.
- There is one master at a time. It is no different from the others; it only serves as
  master for now. When it goes down another live device takes over by itself.
- The user sets the order in which devices become master.
- Groot is a product: which devices somebody adds, and how they set them up, is their own preference.
- Work on different devices runs in parallel, such as Mac control on the Mac and research on the Pi.
- What a device can't do goes to the best live device that can, or queues if none is live.
- A Mac is controlled only from that Mac.
- Memory, made tools, workspaces, notebook, schedules, reminders, to-dos and activity are on
  every device. Memories about one device belong to that device.
- Settings, keys and sign-ins sync. No second sign-in on a new device.
- Android comes in phase 2.

Everything below that isn't in this list is a proposal of the design.

## How it feels

```
Mac   "Compare these three Pi cases."          The Mac answers.
      (you close the lid)
Pi    "Which one is cheapest?"                 Same conversation: it knows the three.
Pi    "Write a script that tracks its price."  Needs Claude Code. You say yes on the Pi.
                                               The Mac sleeps: "I'll start it when your Mac is up."
      (you open the Mac)
Mac   "The price script is ready."             Told where you are now.
```

A new page, **Settings → Devices**, and `groot devices` for a terminal:

```
Devices                                              [Add a device]
  1  Raspberry Pi    there now, master
  2  MacBook         this device          Claude Code
  3  Office Mac      last seen 14:10      Codex
  Drag to choose who becomes master first.

Waiting for a device
  Price script        needs Claude Code   asked 13:52      [Cancel]
```

## What the user chooses

All of it on **Settings → Devices** and with `groot devices`. Nobody has to open it: the defaults work.

| Choice | Default |
| --- | --- |
| The order in which devices become master | Those without a battery first, then as they were added |
| Whether this device can be master | Yes |
| Where reminders ring | Where Groot was last used, or everywhere if that was over 10 minutes ago. Also: always everywhere, or on chosen devices |
| Whether this device takes work from the others | Yes |
| Where an MCP server that runs a command runs | Every device. Also: only this one |
| Whether this device listens for Groot's name | As today, set on each device |
| Any other setting, on this device only | The same everywhere |

When no device in the list is always on, the page says so: "Reminders wait while all your devices sleep."

## Words used here

- **Device**: a machine that runs the whole Groot service. A machine that only listens and
  speaks for another host (`GROOT_SERVICE_URL`) stays possible, and isn't one.
- **Peer**: another of the user's devices.
- **Live**: it answered a peer in the last few seconds.
- **Master**: the device that looks after what must happen once.

## The parts

### 1. Devices: joining, trusting and leaving

- **Connecting.** Devices connect straight to each other with [iroh](https://github.com/n0-computer/iroh), an open
  source (MIT or Apache 2.0) peer-to-peer library with official Python and Kotlin builds. A device's address is its
  public key, and everything between two devices is encrypted from one to the other. No account, no VPN.
  - On the same network they talk with nobody in between and without internet. iroh's Python build has no search of
    the local network, so a device keeps the same port and remembers where the others were. If both get a new address
    at once and there is no relay, they lose each other until the user joins them again.
  - On different networks, two devices behind routers can't find each other alone. A **relay**, a small machine on the
    internet, introduces them. Mostly they then talk directly. For about one connection in ten the relay passes the
    encrypted traffic on. It sees the devices' keys, internet addresses, times and amounts, never what is said.
  - The user chooses *Connect away from home*: on, only on my own network, or through a relay of my own (its address).
  - With no relay in reach, each device works on its own copy, and they catch up when they next meet.
  - iroh's free public relays are meant for development and hobby use, with no promise of uptime. They are the
    default, and the setting offers a relay of one's own, which one person can run for their friends too.
  - The API still listens on loopback only. The connection between devices is a separate door that takes only keys on
    the user's list of devices, checked before anything is read. It is one replaceable part (`iroh` is imported in one module).
  - Tailscale is no longer needed for this. `docs/always-on.md` keeps it for iPhone Shortcuts.
- **Adding.** *Add a device* shows a one-time code, valid for 10 minutes. On the new machine the
  installer asks for it (`groot devices join`). The first device shows the name of the newcomer
  and asks for a yes. The newcomer then gets a full copy and is ready.
- The code holds the first device's key and a one-time secret, so the newcomer knows whom to reach and that it is them.
- **Keys.** Every device has a key pair of its own; the private key never leaves it. It is the device's
  address too. The API token stays what local clients use, one per
  device, never synced.
- **Joining with data already there.** A machine that had a Groot of its own is asked once:
  add what it knows to the shared data, or replace it. A backup is kept either way.
- **Removing.** The peer's key stops working at once. *I still have it*: it erases its
  shared data and sign-ins when it next hears from a peer, but not its backups. *It's lost*: Groot also ends the sign-ins that
  device held, lists by name the keys it can't end itself (a bot token, an MCP server's key),
  and asks the user to sign in once more. That reaches the other devices by itself.

### 2. One set of data on every device

- Every device has a full copy and reads only that. No question waits for the network to
  read memory, to-dos or anything else Groot keeps.
- A change is made on the device at once. The others are told that there is something new, and each asks
  for what it doesn't have yet, from any device that is there. Live devices have a change within 2 seconds.
- **No device puts the changes in order.** Each change carries the time it was made and the device that made it.
  The time is a clock that never runs backwards and that moves ahead of every change it has seen, so a device
  whose clock is slow can't lose to a change it already knew. Of two changes, everybody can tell which is later,
  so any two devices can catch up with each other, in any order and as often as they like, and end
  up with the same data. Who is master makes no difference to it.
- Two changes to different things are both kept, also two parts of one thing: its text here and its
  date there. Two changes to the same part: **the later one stays**. When neither device had seen the other's, the
  earlier is kept for `retention_days`, listed in Privacy and shown in the board's Activity, where the user can
  put it back. In the notebook it is a revision.
- `profile.md`: learned facts merge one by one. The part the user writes by hand is one thing:
  the later one stays and the other is kept beside it.
- With nobody in reach, a device goes on alone. What it changed is noted in the same step as the change itself, so
  it survives a restart, and the others get it when they next meet. A change that arrives twice counts once.

An example, with a laptop, a desktop and a mini PC:

| | What happens | Laptop | Mini PC | Desktop |
| --- | --- | --- | --- | --- |
| 1 | "Add milk to my to-dos", said to the laptop at 9:00. It is on the laptop's list at once. | *milk* | | asleep |
| 2 | The mini PC hears that there is something new, and fetches it. | *milk* | *milk* | asleep |
| 3 | The desktop wakes and asks for what it missed. The laptop is off by now: the mini PC has it. | off | *milk* | *milk* |
| 4 | At 9:20 the laptop, offline, makes it "oat milk". At 9:25 the desktop makes it "2 milks". | "oat milk" | "2 milks" | "2 milks" |
| 5 | The laptop is back. 9:25 is later, so "2 milks" stays everywhere. "oat milk" can be put back. | "2 milks" | "2 milks" | "2 milks" |
| 6 | The mini PC goes down. Nothing changes for the others: they go on with each other. | "2 milks" | off | "2 milks" |

- Deleting is a change too, and it wins over an edit. A device that was away deletes before
  it does anything else. "Delete the journal" means on every device, and Privacy says which haven't yet.
  Forgetting or deleting for good also erases the text from kept versions. What travels is how things are now,
  never a list of past texts: forgetting really forgets.
- Retention stays as it is, and holds on every copy.

| Goes everywhere | Stays on the device |
| --- | --- |
| `reminders.db`, `todos.db`, `tasks.db`, `workspace.db`, `workspace-files/`, `board.db`, `toolbox.db`, `profile.md`, `rulebook.toml` | `device-id`, `device-key`, `api-token`, the list of devices itself (they tell each other) |
| `journal.db`, `trace.db`, `groot.db` (activity, proposals, what was already sent, usage) | `helper.json`, `voice.sock`, `sandbox`, `tmp/`, `logs/`, `backups/`, `sync.db`, `known-tools.json` |
| Settings and sign-ins (part 3), `servers.toml`, `discord-seen`, `voice-id.json` | whether Voice ID is on, `models/`, `mail-labels.jsonl`, `bakeoff-*.md`, how the Mac app looks (text size, light or dark, where its windows are) |

- Each store keeps its own database, as now. Copying is one mechanism beneath them that knows
  rows, never one per store: the database notes by itself which part of which row changed. Rows numbered by a counter (`journal`, `trace`, `briefings`) get an id
  that is unique across devices.
- Devices with different versions of Groot: a device never applies a change it doesn't
  understand. It stops syncing data, says that one of them needs an update, and still answers questions.
  Who is live and who is master is agreed in a small protocol of its own that works across
  versions, so such a device still follows the master: it runs no timers and renews no sign-in.

### 3. Set up once

- Each setting is marked in `config.py` as **everywhere** or **this device**. This device: `host`, `port`,
  `data_dir`, `servers_file`, `fixtures_dir`, `agent_root`, `service_url`, `voice_arm_at_start` (no
  device opens another's microphone), a new `can_be_master` (on by default), the
  loopback addresses (`compat_base_url`, `local_text_port`, `google_redirect_port`), `local_text_model`,
  `notify_channel`'s banners, its name, whether it takes work, and voice engines, models, microphones and speakers. All others, wake
  phrases included, go everywhere.
- Shared settings live in one owner-only file in the data folder. A value in a device's own `.env`
  wins there, and Settings marks it *Only on this device*. The first time, the shared ones move from `.env`
  to that file, and `.env` is backed up.
- Groot reads most settings as it starts. When a shared one changed on another device, the service starts again once it has
  nothing to do, and the voice does too, listening again only if it was. That takes a second or two.
- `scheduler_enabled` goes everywhere and now only means whether there are timers at all. If it was on
  on either side when a device joins, it stays on.
- A device that joins gets its own banners turned on, if the others show them.
- Names in `.env` that aren't Groot settings are never sent anywhere.
- **Model keys.** `ANTHROPIC_API_KEY` and `OPENAI_API_KEY`, read from the environment today, can also be set in
  Groot, and then go everywhere. The environment still wins. A server on one machine, such as OCP, stays
  there: the other devices need another provider, set as *Only on this device*.
- **Sign-ins** (ChatGPT, Google, Google files, browser sign-ins to MCP servers) go
  everywhere. Only the master renews ChatGPT's and those to MCP servers, and passes the new one on before using it. A device that
  needs a fresh one asks the master. Google's doesn't change when it is used, so each device gets its own access with it.
  - ChatGPT replaces its refresh token at each renewal, and a spent one is refused. OpenAI documents
    moving a sign-in to another of the user's machines, which then renews it. It doesn't say
    that both may go on using it: this has yet to be tried. Each device keeps a host id of its own.
  - An access token lasts an hour. A device renews only if it is master and knows it has the newest sign-in. A master
    remembers which devices were there while it was: only they had the newest. After a sleep or a restart
    it renews nothing until it has heard from each of them, or from every device that may become master, or has caught up
    with one that has the newest.
  - A device that comes back alone with a token that may be spent doesn't try it. Reminders need
    no model and go on. Asked a question, it says which device it can't reach, and that signing in here works too.
  - Signing in on any device fixes all of them.
  - Two devices cut off from each other for over an hour, both in use, can still end the sign-in. That is rare and accepted.
- **MCP servers the user added** go everywhere with their permission levels and secrets. One that runs a
  command has a new choice, *Runs on*: every device (the default, since the user wants one setup for all) or only
  this one, for a server that reads this machine's files or apps. Where the
  command isn't found or doesn't start, its calls are handed over (part 6).
- **Made tools** go everywhere. An approved folder is approved on one device, by name: the same path on another
  isn't covered. A tool with a folder runs only there. From elsewhere, or on a timer, the run is handed
  over whole on a timer's terms (`read` calls only), with the taint of the question. While that device is
  away, its timer waits. Its script can only be changed there, since a change is tried out first.
- Claude Code's and Codex's own sign-ins belong to those programs. Groot never reads or copies them.
- Everything secret travels only between the user's devices, encrypted, and is stored owner-only.
  Every device therefore holds everything: the Devices page says so, and asks for disk encryption.

### 4. The master

- It does what must happen once: the timers (`core/scheduler.py`: reminders, briefing, alerts, heads-ups,
  learning, made tools), renewing sign-ins and holding the Discord connection. It doesn't
  answer other devices' questions.
- The master is the live device highest in the user's order. The default puts machines without a battery
  first, since they are more often on and rarely hand over. Being master doesn't make answers faster or slower.
- **Taking over.** After 30 seconds without the master, the next live device takes over, and each one further down
  waits 20 seconds longer. It does so under a new number that counts up. Peers ignore a master with a lower number. A reminder due meanwhile is at
  most 2 minutes late.
- **Coming back.** A device that wakes or starts runs no timer until it has asked its peers who is
  master and has caught up. One higher in the order takes the role back after being up for 2
  minutes, between jobs, never during one. A Mac that wakes for a moment in its sleep changes nothing.
- What was sent is written down before anything else is done with it, so a new master doesn't send it again.
- **Cut off from each other**, devices can't tell "gone" from "out of reach", and each side has a
  master. A reminder may then ring on both: twice is better than never. Afterwards the lower number
  gives way and both sides' changes are merged as in part 2.
- With one device, that device is the master and all goes on as today.
- A device with `can_be_master` off never becomes master.

### 5. The same assistant everywhere

**The conversation follows the user.**

- When an answer is done, the device passes the conversation to its live peers: the
  transcript, what it was exposed to (`RunState`, taint included), its notes and its scope. It stays in memory
  there too, never on disk, and is dropped under the same rules as now.
- The next question on any device continues it, within `conversation_minutes`, as if it had been asked
  on the first one. Each adapter writes and reads its own transcript (`LLMSession`). When
  that can't be done (another model, a transcript held by the provider, too large), the new
  device starts as `_compact` does today: the last exchanges and the same permission state.
- Screenshots don't travel: a note takes their place.
- For this to work, every device gives the model the same instructions and the same tools in the same order.
  What differs is told as a note: which device this is, and the memories about it.
- A tainted conversation is tainted everywhere.

**Two devices at once.** Questions run side by side, each on its own device, both from the last finished
state. The conversation the user goes on with is the one asked last. The other reaches it as a note
("meanwhile on the Pi you asked…"), as background work does now.

**Memories about a device.** "The Pi is in the kitchen" is kept with the device it is about. It is copied like
the rest, so nothing is lost, but only that device brings it into a conversation. Any device can look it up.

**Where Groot speaks.** Answers go where the question was asked. Finished background work, reminders and
other notifications go to the device used last. If nothing was used in the last 10 minutes, nobody knows where the
user is: a reminder then goes to every live device. The user can
choose *always everywhere* or *these devices* instead. A device that can't
show or say it is passed over. *Used* means a question, a click in Groot or, on a Mac, the keyboard or
mouse. Only the time is shared. Discord gets what it gets now.

**One yes, one run.** A proposal shows on the device in use and can be answered on any. The device that made it
decides: it takes the first answer and runs it, so nothing that reaches other people can run twice. If that
device is away, the old card can't be confirmed. Groot offers the same thing as a new card here, and says that the
first may already have run if the user said yes to it.

**One of them answers.** When several devices in a room hear "Hey Groot", one does: the one that heard it
loudest. They agree while the user is still speaking, so the answer isn't later for it.

### 6. Work for another device

- Each device tells its peers what it can do: Claude Code, Codex, each MCP server that works there.
- A server that doesn't work here is still listed here, with the same tools in the same words. This device asks one where it works
  what they look like, once, and keeps that (`known-tools.json`). What a tool may do is always this device's own setting.
- **Best device**: the one in use if it can do it, else the first live one in the user's order that can and
  takes work from others.
- What is handed over is one tool call (or one run of a made tool, part 3), never a conversation. It keeps its permission level and goes through
  `_execute` where the question was asked, so a card appears where the user is. The device that does it checks
  again that the call comes from a peer, that the tool may be handed over and that its level
  is the same. For a write, it runs only what the confirmed proposal holds, and
  only once. When no answer comes back, no other device is asked: the user is told that it may have happened.
- **Never handed over**: `local_control`, `local_input`, the screen, internal tools. A Mac's helper takes steps
  only from the service on the same Mac. The hub refuses them on both sides.
- Files for an agent run are read where they are, inside that device's `agent_root`, and travel as the text
  the run is given today. Its report goes to the notebook, so it is everywhere.
- **Waiting.** An agent run with no live device that can do it waits after the user's yes, exactly as
  confirmed. The device where it was proposed keeps it and gives it out once, when one that can do it is live. It is listed under Devices and with the
  notebook's other runs, can be cancelled from any device, and is dropped after 7 days with a word to the user. Other calls don't wait: the model is told
  which device is needed and that it is away.
- A device that goes down during a run leaves it cut off, as a restart does now. The user is told and can start it again.

## Rules in AGENTS.md this changes

These change with the part that needs them, and not before:

- One bearer token becomes one for each device's own clients, and a key per device between peers. The API stays on
  loopback; the door between devices is new, and takes only the keys of the user's devices.
- "A server's secrets live only in `~/.groot/servers.toml`" and "tokens are read by the model adapter alone": they are
  also copied to the user's own devices, by the sync code alone. Never to a tool, a log or the model.
- A conversation "in memory only": in the memory of the user's own devices.
- "What Groot keeps is on this machine": on the user's devices. Privacy lists them.
- New: a peer is a device, not a client. It can't ask questions as the user, confirm a proposal the user
  didn't, or reach `local_control` or `local_input`.

## Speed

Nothing here is on the path of an answer. Sending changes and conversations happens after it, on the side, as the
trace is written. Today Groot's own share of a question is 19 ms (typical, last 14 days), of 4.0 s in all. It must
stay there with peers live, slow and gone. `benchmarks/control_latency.py` gets those three cases, and
`benchmarks/live_model.py` is run before and after the tools and instructions are made the same everywhere.

## It works when

Tested with two and three services on one machine and a fake clock, then on real machines: one alone, two Macs,
and a Mac with a Linux machine. The names are examples:

1. The Mac's lid is closed at 9:00. The 9:05 reminder is heard from the Pi, once, by 9:07. The Mac wakes at 9:10 and doesn't repeat it.
2. A question on the Mac, lid closed, a follow-up on the Pi: it knows what it is about.
3. During a task on the Mac, the Pi answers a question. Neither waits.
4. A to-do added on the Pi is on the Mac's board within 2 seconds.
5. A new Pi joins with a code and answers from calendar and mail, with no sign-in at all.
6. A Claude Code job asked for on the Pi waits while the Mac sleeps, runs once when it wakes, and the user is told where they are.
7. The network is cut for 10 minutes and both devices are used. Afterwards both have both sets of changes.
8. The ChatGPT sign-in lasts through 24 hours of masters changing, and a device coming back alone with an old token doesn't try it.
9. A removed device gets nothing from any peer from that moment.
10. A peer asking for a click on the Mac is refused.
11. A proposal answered on two devices at the same moment runs once.
12. A conversation that read mail on the Mac still asks before an unasked change to memory on the Pi.
13. `groot perf` shows no change with one device, and none beyond noise with two.

## Order of building

Each part gets a plan of its own, can be merged by itself and leaves Groot working with one device.

0. **Three trials, thrown away afterwards.** Do two devices connect with iroh on one network without internet, and from
   two different networks? If not, another way of connecting is chosen before part 1. Does a ChatGPT conversation go on, word for word, from another machine?
   Does one sign-in serve two machines with one renewing it, and does using a spent token end it or only fail? The trials use
   a ChatGPT sign-in made for them, never Groot's own. If the conversation can't move, part 5 uses the last exchanges
   instead. If the sign-in can't be shared, ChatGPT needs one sign-in per device: back to the user.
1. **Devices**: joining, keys, the list, who is live, removing.
2. **Data** on every device.
3. **Set up once**: settings and sign-ins.
4. **The master**: order, taking over, timers, Discord. *From here a sleeping Mac no longer loses reminders.*
5. **The same assistant**: the conversation, where Groot speaks, who answers.
6. **Work for another device**, and waiting for one.

They were built one after the other on one branch.

## Phase 2: Android, in outline

An app with a small thinker of its own. It calls the model directly, with the same instructions, memory, conversation
and permission rules, for chat, memory, to-dos, reminders, the calendar as last copied and the phone's own controls.
Everything else is handed over as in part 6. Groot's own code won't run there as it is: `pydantic-core` and
`cryptography` publish no Android builds. The phone is controlled only from the phone, through Android's
accessibility service. It never becomes master: Android pauses apps in the background.
So phase 1 must not assume that a peer can be master, runs every tool or holds everything.

## What changed while building

- **The later change stays, and nobody orders changes.** The approved design had the master number every change. With a time on
  each, any two devices can merge directly, whoever is master and whether one is there at all. It is less to go wrong, and
  a change made at 9:25 now wins over one made at 9:20 even if the older one arrives last.
- **A reminder doesn't stop everywhere once it is dismissed on one device.** The banners of macOS and Linux don't tell
  Groot that they were dismissed. It goes to one device while Groot knows which one is in use.
- **No preset says "only here".** None of today's reads one machine's files.
- **A timer of a tool that reads a folder waits for its device** instead of skipping it.
- **`discord-seen` goes everywhere**, so that a new master answers what was written meanwhile, once.
- **A newcomer's banners** are turned on when the others have them. Its voice is not.
- **Voice ID** came to Groot meanwhile. The learned voice is on every device, a row for each microphone; the switch and
  the model stay on each. When the nearest device doesn't recognize the user, the next one that does answers.
- **A proposal runs only where it was made, as it was made there.** The table of proposals is on every device, so another one
  could otherwise have slipped in a row that looks confirmed. Each device remembers which it proposed itself.
- **What grows old is no deletion.** Each device drops old rows by its own settings; the others keep theirs for as long as
  theirs say.
- **Signing in again clears only that sign-in**, not all that a device may have missed.
- **Every draft of the notebook is kept** when two devices edited an entry apart, as revisions, and a file that both replaced as a
  document beside it.
- **Reminders don't depend on the master's banners.** They ring wherever they can be shown.
- **A copied data folder** is told from its original when it joins, and gets an id of its own.

Not tried yet: one ChatGPT sign-in renewed by one device and used by several over a day, and two devices on two
different home networks. Both need the user's own machines and a sign-in made for the trial.

## Was left to the builder

- How changes are captured: triggers in SQLite. `storage/sync.py` explains it.
- The version of iroh: 2.0.0.
- Devices say hello every 10 seconds and count as live for 25.
- The look of the Devices page, in the style of the other pages.
