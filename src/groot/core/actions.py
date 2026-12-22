"""Confirming or rejecting a proposed write.

A confirmed action runs exactly as stored: the model is not asked again, so
what you saw is what runs.
"""

import time
from dataclasses import dataclass
from datetime import datetime, timedelta

from groot.domain.permissions import PermissionLevel
from groot.errors import GrootError, ToolError
from groot.storage.actions import ActionStatus, ActionStore, PendingAction
from groot.storage.trace import NO_TRACE, Trace
from groot.tools.hub import ToolHub


class ActionError(GrootError):
    """The action cannot be confirmed: unknown, already decided, or expired."""


@dataclass(frozen=True)
class ActionResult:
    action: PendingAction
    status: ActionStatus
    output: str


class ActionExecutor:
    def __init__(
        self, hub: ToolHub, store: ActionStore, *, ttl: timedelta, trace: Trace = NO_TRACE
    ) -> None:
        self._hub = hub
        self._store = store
        self._ttl = ttl
        self._trace = trace

    def pending(self, now: datetime) -> list[PendingAction]:
        live = []
        for action in self._store.pending():
            if now - action.created_at > self._ttl:
                self._store.decide(action.id, ActionStatus.EXPIRED, now)
            else:
                live.append(action)
        return live

    async def confirm(self, action_id: str, now: datetime) -> ActionResult:
        action = self._pending_action(action_id, now)
        tool = self._hub.get(action.tool)
        if tool is None:
            return self._close(action, ActionStatus.FAILED, now, "tool is no longer registered")
        if tool.permission is not action.permission:
            return self._close(
                action, ActionStatus.FAILED, now, "the tool's permission level changed"
            )
        if action.tainted and (
            tool.permission is PermissionLevel.PHYSICAL or tool.server.clean_run_only
        ):
            return self._close(
                action, ActionStatus.REJECTED, now, "not allowed after untrusted content"
            )
        if not self._store.decide(action.id, ActionStatus.EXECUTING, now):
            raise ActionError(f"action {action.id} was decided by another request")
        started = time.monotonic()
        try:
            result = await self._hub.call(tool, action.arguments)
        except ToolError as exc:
            status, output = ActionStatus.FAILED, str(exc)
        else:
            status = ActionStatus.FAILED if result.is_error else ActionStatus.EXECUTED
            output = result.content
        return self._close(
            action,
            status,
            now,
            output,
            expected=ActionStatus.EXECUTING,
            elapsed=(time.monotonic() - started) * 1000,
        )

    def reject(self, action_id: str, now: datetime) -> ActionResult:
        action = self._pending_action(action_id, now)
        return self._close(action, ActionStatus.REJECTED, now, "rejected by you")

    def _pending_action(self, action_id: str, now: datetime) -> PendingAction:
        action = self._store.get(action_id)
        if action is None:
            raise ActionError(f"no action {action_id!r}")
        if action.status is not ActionStatus.PENDING:
            raise ActionError(f"action {action_id} is already {action.status.value}")
        if now - action.created_at > self._ttl:
            self._store.decide(action_id, ActionStatus.EXPIRED, now)
            raise ActionError(f"action {action_id} expired; ask again")
        return action

    def _close(
        self,
        action: PendingAction,
        status: ActionStatus,
        now: datetime,
        output: str,
        *,
        expected: ActionStatus = ActionStatus.PENDING,
        elapsed: float | None = None,
    ) -> ActionResult:
        if not self._store.decide(action.id, status, now, output, expected=expected):
            raise ActionError(f"action {action.id} was decided by another request")
        # On the timeline of the question that proposed it.
        self._trace.step(
            action.request_id,
            "action",
            action.tool,
            status=status.value,
            duration_ms=elapsed,
            detail={"action": action.id, "arguments": action.arguments, "result": output},
        )
        return ActionResult(action=action, status=status, output=output)
