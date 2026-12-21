"""Where a request's time went, stage by stage, for `groot perf`.

A stage is a name and the milliseconds spent in it, summed over its passes:
`model` (waiting for the model, one pass per round), `tool:<name>` (one tool,
one pass per call) and the voice client's own stages: `voice:pause`,
`voice:transcribe` and `voice:helper`.
Only names and numbers: never a question, an answer or a tool's arguments.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Literal

MODEL = "model"
TOOL = "tool:"
VOICE = "voice:"
# What the voice client measured before asking, sent with the question.
type VoiceStage = Literal["pause", "transcribe", "helper"]


@dataclass
class Stage:
    ms: float = 0.0
    count: int = 0


@dataclass
class Timings:
    stages: dict[str, Stage] = field(default_factory=dict)

    def add(self, name: str, ms: float, count: int = 1) -> None:
        stage = self.stages.setdefault(name, Stage())
        stage.ms += ms
        stage.count += count

    @contextmanager
    def measure(self, name: str) -> Iterator[None]:
        started = time.monotonic()
        try:
            yield
        finally:
            self.add(name, (time.monotonic() - started) * 1000)

    def merge(self, other: "Timings") -> None:
        for name, stage in other.stages.items():
            self.add(name, stage.ms, stage.count)

    def total_ms(self) -> float:
        return sum(stage.ms for stage in self.stages.values())

    def as_ms(self) -> dict[str, int]:
        """Whole milliseconds per stage, slowest first."""
        ordered = sorted(self.stages.items(), key=lambda item: -item[1].ms)
        return {name: round(stage.ms) for name, stage in ordered}
