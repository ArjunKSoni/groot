"""`groot perf`: where your questions' time went, and what would make them faster."""

from groot.config import Settings
from groot.domain.timing import HELPER, MODEL, PAUSED, TOOL, VOICE
from groot.storage.request_log import OTHER, Performance, StageStats

_NAMES = {
    MODEL: "waiting for the model",
    OTHER: "Groot itself",
    VOICE + "pause": "voice: silence that ends a question",
    VOICE + "transcribe": "voice: speech to text",
    VOICE + "speaker": "voice: checking it is you",
    VOICE + "helper": "voice: Mac helper taking the question",
    HELPER + "act": "Mac helper: doing the step",
    HELPER + "settle": "Mac helper: waiting for the screen",
    HELPER + "capture": "Mac helper: screenshot",
    PAUSED: "paused by you",
}


def seconds(ms: int) -> str:
    return f"{ms} ms" if ms < 1000 else f"{ms / 1000:.1f} s"


def stage_name(stage: str) -> str:
    if stage in _NAMES:
        return _NAMES[stage]
    return stage.removeprefix(TOOL).replace("__", ": ")


def report(perf: Performance, settings: Settings, *, days: int) -> list[str]:
    if not perf.requests:
        return [f"No timed questions in the last {days} day(s). Ask Groot something first."]
    instant = f", {perf.instant} of them instant" if perf.instant else ""
    lines = [
        f"Last {days} day(s): {perf.requests} question(s){instant}. "
        f"Typical {seconds(perf.median_ms)}, slowest 5% {seconds(perf.p95_ms)} or more.",
        "",
        f"{'Where the time goes':<44}{'share':>6}{'typical':>9}{'slow':>9}{'in':>6}",
    ]
    for stage in perf.stages:
        share = round(100 * stage.total_ms / perf.total_ms) if perf.total_ms else 0
        label = stage_name(stage.stage)
        if stage.passes > stage.requests:
            label += f" (x{stage.passes / stage.requests:.1f})"
        lines.append(
            f"  {label[:42]:<42}{share:>5}%{seconds(stage.median_ms):>9}"
            f"{seconds(stage.p95_ms):>9}{stage.requests:>6}"
        )
    lines += ["", "Slowest questions:"]
    for slow in perf.slowest:
        parts = ", ".join(f"{stage_name(name)} {seconds(ms)}" for name, ms in slow.stages.items())
        when = slow.created_at.astimezone(settings.tz).strftime("%a %d %b %H:%M")
        lines.append(f"  {when}  {slow.client:<6} {seconds(slow.total_ms):>7}  {parts}")
    if tips := hints(perf, settings):
        lines += ["", "What would help:", *(f"  - {tip}" for tip in tips)]
    return lines


def hints(perf: Performance, settings: Settings) -> list[str]:
    """Suggestions for the stages that take the most time, from what was measured."""
    stages = {stage.stage: stage for stage in perf.stages}
    share = (
        {name: stage.total_ms / perf.total_ms for name, stage in stages.items()}
        if perf.total_ms
        else {}
    )
    tips: list[str] = []
    if (model := stages.get(MODEL)) and share[MODEL] >= 0.4:
        rounds = model.passes / model.requests
        tips.append(
            f"The model takes {round(100 * share[MODEL])}% of the time, {rounds:.1f} round(s) a "
            f"question at {seconds(model.median_ms // max(1, round(rounds)))} each. "
            + (
                "GROOT_EFFORT=low makes each round quicker."
                if settings.effort != "low"
                else "A faster model or provider makes each round quicker."
            )
        )
    steps = [s for name, s in stages.items() if name.startswith((TOOL + "computer__", HELPER))]
    spent = sum(s.total_ms for s in steps)
    if steps and perf.total_ms and spent / perf.total_ms >= 0.2:
        # The helper's stages are parts of the same steps: count the steps once.
        passes = sum(s.passes for n, s in stages.items() if n.startswith(TOOL + "computer__"))
        tips.append(
            f"Mac steps take {round(100 * spent / perf.total_ms)}% of the time, "
            f"{seconds(spent // max(1, passes))} each: the helper waits until the screen "
            "stops changing (an app that keeps animating, such as a playing video, makes "
            "it wait longest), then takes a screenshot."
        )
    pause = stages.get(VOICE + "pause")
    if pause and share[VOICE + "pause"] >= 0.1 and settings.voice_pause_seconds > 0.8:
        tips.append(
            f"Voice waits {settings.voice_pause_seconds:g} s of silence before it answers: "
            "a lower voice_pause_seconds answers sooner, but may cut you off mid-sentence."
        )
    transcribe = stages.get(VOICE + "transcribe")
    if transcribe and transcribe.median_ms >= 800 and settings.voice_stt == "whisper":
        tips.append(
            f"Speech to text takes {seconds(transcribe.median_ms)}: a smaller "
            f"voice_whisper_model than {settings.voice_whisper_model} is quicker."
        )
    tips += _slow_tools(stages, perf.requests)
    return tips


def _slow_tools(stages: dict[str, StageStats], requests: int) -> list[str]:
    """Tools other than Mac steps whose typical call takes over two seconds."""
    return [
        f"{stage_name(name)} typically takes {seconds(stage.median_ms)} "
        f"({stage.requests} of {requests} question(s)): its server is slow to answer."
        for name, stage in stages.items()
        if name.startswith(TOOL)
        and not name.startswith(TOOL + "computer__")
        and stage.median_ms // max(1, round(stage.passes / stage.requests)) > 2000
    ]


def one_line(timings: dict[str, int]) -> str:
    """A single answer's timing, for `groot ask --timing`."""
    total = sum(timings.values())
    parts = ", ".join(f"{stage_name(name)} {seconds(ms)}" for name, ms in timings.items() if ms)
    return f"Took {seconds(total)}: {parts}."
