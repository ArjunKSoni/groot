"""Generate a rolling, metadata-only performance review queue."""

import hashlib
import os
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from groot.config import Settings
from groot.domain.backlog import BACKLOG
from groot.domain.timing import MODEL, PAUSED, TOOL, VOICE
from groot.errors import GrootError

_PHASES = {
    "helper:act",
    "helper:settle",
    "helper:capture",
    "voice:pause",
    "voice:transcribe",
    "voice:speaker",
    "voice:helper",
    MODEL,
}
_TOOLS = {
    "computer": "click screenshot scroll wait wait_for do_steps open_app open_url press_key",
    "workspace": "read find edit runs start_run",
    "rules": "list_events find_events",
}


def label(name: str) -> str:
    server, _, tool = name.partition("__")
    if tool in _TOOLS.get(server, "").split():
        return name
    return "operation-" + hashlib.sha256(name.encode()).hexdigest()[:12]


def database(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)


def report(settings: Settings, now: datetime) -> str:
    since = now - timedelta(days=7)
    groups: dict[tuple[str, str, int, str], list[tuple[int, int, int, int]]] = defaultdict(list)
    stages: dict[str, dict[str, tuple[int, int]]] = defaultdict(dict)
    requests: dict[str, tuple[int, int, bool]] = {}
    with closing(database(settings.db_path)) as db:
        for rid, stamp, latency, failed, name, ms, count in db.execute(
            """
            SELECT r.id, unixepoch(r.created_at), r.latency_ms, r.outcome='error',
                   t.stage, t.ms, t.count
            FROM request_log r LEFT JOIN request_timing t ON t.request_id=r.id
            WHERE r.client!='timer' AND r.outcome IN ('ok','error')
            AND unixepoch(r.created_at) BETWEEN ? AND ?
        """,
            (int(since.timestamp()), int(now.timestamp())),
        ):
            if type(latency) is int and latency >= 0:
                requests[rid] = stamp, latency, failed
                if (
                    isinstance(name, str)
                    and type(ms) is int
                    and ms >= 0
                    and type(count) is int
                    and count >= 0
                ):
                    stages[rid][name] = ms, count

    observed: Counter[tuple[str, str]] = Counter()
    errors: dict[str, Counter[str]] = defaultdict(Counter)
    coverage = "Trace unavailable or disabled. Tool errors unknown."
    if settings.trace_enabled and settings.trace_db_path.is_file():
        try:
            with closing(database(settings.trace_db_path)) as db:
                for rid, name, kind, failed_step in db.execute(
                    """
                    SELECT request_id,name,kind,status='error' FROM steps
                    WHERE kind IN ('model','tool')
                    AND at BETWEEN ? AND ?
                """,
                    (since.timestamp(), now.timestamp()),
                ):
                    if rid in requests and isinstance(name, str):
                        observed[rid, kind] += 1
                        if kind == "tool" and failed_step:
                            errors[rid][name] += 1
            coverage = "Tool errors from retained trace steps only. Missing steps are possible."
        except sqlite3.Error:
            errors.clear()
            observed.clear()

    for rid, (stamp, latency, failed) in requests.items():
        parts = stages.get(rid, {})
        rounds = parts.get(MODEL, (0, 0))[1]
        calls = sum(n for k, (_, n) in parts.items() if k.startswith(TOOL))
        rounds = max(rounds, observed[rid, "model"])
        calls = max(calls, observed[rid, "tool"])
        total = max(0, latency - parts.get(PAUSED, (0, 0))[0]) + sum(
            ms for k, (ms, _) in parts.items() if k.startswith(VOICE)
        )

        def check(
            title: str,
            value: int,
            limit: int,
            unit: str,
            action: str,
            evidence: tuple[int, int, int] = (stamp, rounds, calls),
        ) -> None:
            if value >= limit:
                groups[title, unit, limit, action].append((value, *evidence))

        check("Question time", total, 15000, "ms", "Compare stage totals with service latency.")
        check("Model rounds", rounds, 5, "rounds", "Check if independent reads can share a round.")
        check("Tool volume", calls, 6, "calls", "Look for redundant reads or polling.")
        check("Request failure", int(failed), 1, "failure", "Reproduce with a sanitized fixture.")
        for name, (ms, n) in parts.items():
            if name.startswith(TOOL):
                op = label(name.removeprefix(TOOL))
                check(op + " repeated", n, 3, "calls", "Check whether each call advanced the task.")
                check(op, ms, 3000, "ms", "Separate call cost from repeated calls.")
            elif name in _PHASES:
                check(
                    name,
                    ms,
                    10000 if name == MODEL else 2000,
                    "ms",
                    "Benchmark this stage separately with a fixed input.",
                )
        for tool, num in errors[rid].items():
            check(
                label(tool) + " failed", num, 1, "errors", "Check error handling and retry bounds."
            )

    lines = [
        "# Groot performance backlog",
        f"{since.isoformat()} through {now.isoformat()}",
        f"{len(requests)} completed questions including errors, {len(stages)} with timing.",
        coverage,
        "Review candidates only. Repetition may be intentional. "
        "Stage totals per question. Counts are lower bounds from timings and trace.",
        "",
    ]
    issues = []
    for (title, unit, limit, action), hits in groups.items():
        peak, stamp, rounds, calls = max(hits)
        high = peak >= 2 * limit or len(hits) >= 3
        issues.append(
            (
                not high,
                -len(hits),
                f"## {'High' if high else 'Review'} — {title}\n"
                f"Questions meeting >= {limit} {unit}: {len(hits)}. Peak {peak} {unit} at "
                f"{datetime.fromtimestamp(stamp, UTC).isoformat()} "
                f"({rounds or 'unknown'} model rounds, {calls or 'unknown'} calls). {action}\n",
            )
        )
    lines.extend(item for _, _, item in sorted(issues))
    if not issues:
        lines.append("No observed threshold crossings.")
    return "\n".join(lines) + "\n"


def publish(settings: Settings, path: Path = BACKLOG) -> str:
    try:
        content = report(settings, datetime.now(UTC))
        if path.parent.is_symlink():
            raise GrootError("Refusing linked backlog directory")
        path.parent.mkdir(mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as tmp:
            tmp.write(content)
        try:
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        return content
    except (sqlite3.Error, OSError) as exc:
        raise GrootError(
            "Cannot refresh backlog. Check Groot databases and output permissions."
        ) from exc
