"""`profile.md` as what can change by itself: each learned fact, and all the user wrote."""

from collections.abc import Mapping, Sequence
from pathlib import Path

from groot.memory.profile import (
    LEARNED_HEADING,
    PROFILE_TEMPLATE,
    device_of,
    fact_id,
    fact_of,
    is_learned_heading,
    learned_lines,
)
from groot.storage.files import write_private

BY_HAND = "by hand"
FACT = "fact "
# What `groot setup` writes, for the user to fill in: nothing of theirs yet.
_UNWRITTEN = PROFILE_TEMPLATE.strip()


def _key(line: str) -> str:
    return FACT + fact_id(fact_of(line), device_of(line))


class ProfileFile:
    kind = "memory"
    stays = True

    def __init__(self, path: Path) -> None:
        self._path = path

    def paths(self) -> Sequence[Path]:
        return [self._path]

    def read(self) -> dict[str, str]:
        try:
            lines = self._path.read_text().splitlines()
        except FileNotFoundError:
            return {}
        learned = set(learned_lines(lines))
        heading = next((i for i, line in enumerate(lines) if is_learned_heading(line)), None)
        by_hand = [line for i, line in enumerate(lines) if i not in learned and i != heading]
        facts = {_key(lines[i]): lines[i] for i in sorted(learned)}
        text = "\n".join(by_hand).strip()
        return facts if text == _UNWRITTEN else {BY_HAND: text, **facts}

    def write(self, values: Mapping[str, str]) -> None:
        wanted = {key: line for key, line in values.items() if key != BY_HAND}
        # Those that are here stay where they are; the others come after them.
        here = [key for key in self.read() if key in wanted]
        facts = [wanted[key] for key in dict.fromkeys([*here, *wanted])]
        text = values.get(BY_HAND)
        if text is None:
            text = "" if BY_HAND in self.read() else _UNWRITTEN
        if facts:
            text += "\n\n" + "\n".join([LEARNED_HEADING, *facts])
        write_private(self._path, text.strip() + "\n")

    def keeps(self, key: str) -> bool:
        return key == BY_HAND
