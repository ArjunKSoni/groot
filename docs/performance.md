# Where Groot's time goes

Groot times every question, stage by stage, so you can see exactly what makes
an answer slow and what to change. It stores only stage names and
milliseconds, never a question, an answer or what a tool was given.

```sh
uv run groot perf            # the last 7 days
uv run groot perf --days 30 --slowest 10
uv run groot ask --timing "what's on tomorrow?"
```

`groot perf` shows how long a question typically takes and how slow the
slowest 5% get. Then for each stage: its share of all the time, its typical
and slow time per question, and how many questions it was part of. Then it
lists the slowest questions with their own breakdown, and what would help. For
example:

```
Last 7 day(s): 42 question(s), 6 of them instant. Typical 6.1 s, slowest 5% 14.2 s or more.

Where the time goes                          share  typical     slow    in
  waiting for the model (x2.4)                 61%    4.1 s    9.8 s    36
  voice: silence that ends a question          14%    1.2 s    1.2 s    40
  computer: click (x3.0)                       11%    2.1 s    4.0 s     9
  ...

What would help:
  - The model takes 61% of the time, 2.4 round(s) a question at 2.0 s each. GROOT_EFFORT=low makes each round quicker.
  - Mac steps take 11% of the time, 2.1 s each: the helper waits until the screen stops changing (an app that keeps animating, such as a playing video, makes it wait longest), then takes a screenshot.
```

## The stages

| Stage | What it measures |
| --- | --- |
| waiting for the model | Each round trip to the model, summed; `xN` is the rounds a question took. |
| *server: tool* | Each tool call, such as `rules: list_events` or `computer: click`. A Mac step includes the helper's wait for the screen to answer (see [Waiting for the screen](control.md#waiting-for-the-screen)) and its screenshot. |
| Groot itself | Service time no stage accounts for: reading `profile.md`, building the prompt, the hub. |
| voice: silence that ends a question | The pause voice waits for after you stop speaking (`voice_pause_seconds`). Zero for hold-to-talk, where letting go ends the question. |
| voice: speech to text | Turning what you said into text once you finished. With [early recognition](voice.md#early-recognition) most of it happens during the pause, so this is often near zero. |
| voice: Mac helper taking the question | The helper getting ready to fill or act before the question is sent. |

The voice stages come before the service's own time, so a question's total is
the service's time plus them. Instant commands
([control.md](control.md#instant-commands)) show up as a tool and no model.
Timer jobs (briefings, alerts) are left out. Speaking the answer isn't timed
yet.
