"""Words that wake Groot or put it to sleep."""

import re

_NOT_WORD = re.compile(r"[^\w\s]+")


def words(text: str) -> list[str]:
    """Lower-case words, apostrophes dropped: "That's all!" is ["thats", "all"]."""
    return _NOT_WORD.sub(" ", text.lower().replace("'", "").replace("\u2019", "")).split()


def phrases(setting: str) -> list[list[str]]:
    """A comma-separated phrases setting, each phrase as its words."""
    return [said for said in (words(part) for part in setting.split(",")) if said]


def contains(text: str, wanted: list[list[str]]) -> bool:
    """Whether any of the phrases was said, as whole words, anywhere in the text."""
    spaced = f" {' '.join(words(text))} "
    return any(f" {' '.join(phrase)} " in spaced for phrase in wanted)


def is_only(text: str, wanted: list[list[str]]) -> bool:
    """Whether the text is just one of the phrases, and nothing else."""
    said = words(text)
    return bool(said) and said in wanted


def after_wake(text: str, wake: list[list[str]]) -> str:
    """The question in "Hey Groot, what's on tomorrow?": everything after the
    last wake phrase, or after the wake words it starts with. The question
    stream hears a moment before the wake was noticed, so it often begins with
    part of the phrase ("groot, what's on...")."""
    # Keep original punctuation and casing in the question. A recognizer can
    # join punctuation to either word ("Groot,what's...").
    tokens = list(re.finditer(r"[\w'\u2019]+", text))
    normalized = [token.group().lower().replace("'", "").replace("\u2019", "") for token in tokens]
    end = 0
    for phrase in wake:
        for start in range(len(normalized) - len(phrase) + 1):
            if normalized[start : start + len(phrase)] == phrase:
                end = max(end, start + len(phrase))
    if not end:
        # Preroll may start partway through the wake phrase. Never forward
        # unverified words from before the wake detector fired.
        for phrase in wake:
            for offset in range(1, len(phrase)):
                tail = phrase[offset:]
                if normalized[: len(tail)] == tail:
                    end = max(end, len(tail))
    if not end or end == len(tokens):
        return ""
    return text[tokens[end].start() :].strip()
