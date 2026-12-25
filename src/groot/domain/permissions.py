"""Permission levels and the policy the agent loop enforces before every tool call.

A tool's level is set in config/servers.toml when its server is registered,
never by the server itself, so a new tool cannot quietly gain power.
"""

from dataclasses import dataclass, field
from enum import StrEnum


class PermissionLevel(StrEnum):
    READ = "read"
    # Changes only Groot's own data on this machine: nobody else sees it, it
    # reaches no outside system, and one call undoes it (a reminder). Runs
    # without asking, like a read.
    PRIVATE_WRITE = "private_write"
    # Typed by the client into the field the user had focused on their Mac.
    # Never submits, never presses a key, so the user sees it before sending.
    # Runs without asking, even after untrusted content (the user's decision).
    LOCAL_INPUT = "local_input"
    # Clicks, keys and typing on the user's Mac, done by the helper while they
    # watch a task they asked for, and only when the client says it can act.
    # Runs without asking, even after untrusted content: every screen is other
    # people's text. The helper is the guard: it refuses terminals, password
    # managers and password fields, asks before Send/Buy/Delete-style clicks,
    # and Esc stops the task.
    LOCAL_CONTROL = "local_control"
    REVERSIBLE_WRITE = "reversible_write"
    IRREVERSIBLE_WRITE = "irreversible_write"
    PHYSICAL = "physical"


class Decision(StrEnum):
    ALLOW = "allow"
    CONFIRM = "confirm"
    DENY = "deny"


_NO_CONFIRMATION = frozenset(
    {
        PermissionLevel.READ,
        PermissionLevel.PRIVATE_WRITE,
        PermissionLevel.LOCAL_INPUT,
        PermissionLevel.LOCAL_CONTROL,
    }
)


@dataclass
class RunState:
    """What the current run has been exposed to."""

    read_untrusted: bool = False
    # What the user said in this conversation, in their own words.
    said: list[str] = field(default_factory=list)


def decide(level: PermissionLevel, run: RunState, *, clean_run_only: bool = False) -> Decision:
    """Decide whether a tool call may run now.

    `clean_run_only` marks tools that must never act on what other people
    wrote, such as writing to memory. Physical tools always behave this way.
    """
    if run.read_untrusted and (clean_run_only or level is PermissionLevel.PHYSICAL):
        return Decision.DENY
    if level in _NO_CONFIRMATION:
        return Decision.ALLOW
    # Writes others can see or that change what Groot knows, and every
    # physical action, need the user's confirmation.
    return Decision.CONFIRM
