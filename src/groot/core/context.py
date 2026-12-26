"""Select learned facts for focused prompts without editing the profile."""

from groot.agent.routing import Scope
from groot.memory.profile import fact_of, learned_lines
from groot.storage.journal import topic_words

# Keep durable preferences and facts that matter across a category of requests.
_COMMON = {"prefers", "prefer", "always", "never", "language", "timezone", "name"}
_TOPICS = {
    Scope.MAC: {"browser", "screen", "monitor", "mac", "youtube", "chrome", "spotify"},
    Scope.PERSONAL: {"meetings", "meeting", "hours", "calendar", "mail", "manager", "team"},
    Scope.WORK: {"project", "agent", "repository", "workspace"},
}


def relevant_profile(profile: str, question: str, scope: Scope) -> str:
    if scope == Scope.ALL:
        return profile
    lines = profile.splitlines()
    facts = set(learned_lines(lines))
    topic = Scope.MAC if scope == Scope.NAVIGATION else scope
    wanted = _COMMON | _TOPICS[topic] | set(topic_words(question))
    return "\n".join(
        line
        for index, line in enumerate(lines)
        if index not in facts or wanted.intersection(topic_words(fact_of(line)))
    )
