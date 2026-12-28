import json
from pathlib import Path
from typing import Any

import httpx2
import openai
import pytest
from pydantic import ValidationError

from groot.config import Settings
from groot.errors import LLMError
from groot.llm.base import (
    PICTURE_ELSEWHERE,
    SCREENSHOT_LIMIT,
    SCREENSHOT_REMOVED,
    SCREENSHOTS_KEPT,
    ImageInput,
    LLMSession,
    StopReason,
    ToolOutcome,
    ToolSpec,
    Usage,
)
from groot.llm.openai_compatible import TOOL_RESULT_REMOVED, OpenAICompatibleProvider
from groot.llm.registry import build_provider

pytestmark = pytest.mark.anyio

TOOLS = [ToolSpec(name="rules__schedule", description="d", input_schema={"type": "object"})]


def completion(
    message: dict[str, Any], finish_reason: str = "stop", cached: int = 60
) -> dict[str, Any]:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": "claude-opus-5-5",
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
        "usage": {
            "prompt_tokens": 100,
            "completion_tokens": 20,
            "total_tokens": 120,
            "prompt_tokens_details": {"cached_tokens": cached},
        },
    }


def settings_for(tmp_path: Path, **values: Any) -> Settings:
    return Settings(timezone="Asia/Kolkata", data_dir=tmp_path, _env_file=None, **values)


def provider(
    tmp_path: Path, replies: list[httpx2.Response], sent: list[dict[str, Any]], **values: Any
) -> OpenAICompatibleProvider:
    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append({"url": str(request.url), "body": json.loads(request.content)})
        return replies.pop(0)

    client = openai.AsyncOpenAI(
        base_url="http://127.0.0.1:3456/v1",
        api_key="not-needed",
        max_retries=0,
        http_client=openai.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    return OpenAICompatibleProvider(settings_for(tmp_path, effort="high", **values), client)


async def test_tool_round_trip_replays_the_whole_transcript(tmp_path: Path) -> None:
    # Arrange
    sent: list[dict[str, Any]] = []
    tool_call = {
        "id": "call_1",
        "type": "function",
        "function": {"name": "rules__schedule", "arguments": '{"start": "2026-12-10T00:00:00"}'},
    }
    llm = provider(
        tmp_path,
        [
            httpx2.Response(
                200,
                json=completion(
                    {"role": "assistant", "content": None, "tool_calls": [tool_call]},
                    "tool_calls",
                ),
            ),
            httpx2.Response(
                200, json=completion({"role": "assistant", "content": "Standup at 10."})
            ),
        ],
        sent,
    ).open_session(system="be brief", tools=TOOLS)
    llm.add_user_text("tomorrow?")

    # Act
    first = await llm.complete()
    llm.add_tool_outcomes([ToolOutcome("call_1", "no events", is_error=False)])
    second = await llm.complete()

    # Assert
    assert first.stop is StopReason.TOOL_USE
    (call,) = first.tool_calls
    assert (call.id, call.name, call.arguments) == (
        "call_1",
        "rules__schedule",
        {"start": "2026-12-10T00:00:00"},
    )
    assert first.usage == Usage(input_tokens=40, output_tokens=20, cache_read_tokens=60)
    assert (second.text, second.stop) == ("Standup at 10.", StopReason.END)
    one, two = (s["body"] for s in sent)
    assert sent[0]["url"] == "http://127.0.0.1:3456/v1/chat/completions"
    assert one["model"] == "claude-opus-5-5"
    assert one["reasoning_effort"] == "high"
    assert one["tools"][0]["function"]["name"] == "rules__schedule"
    assert "tool_choice" not in one  # OCP refuses forced tool choice
    # Stateless: the second request carries everything, the assistant turn unchanged.
    assert two["messages"] == [
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": "tomorrow?"},
        {"role": "assistant", "content": None, "tool_calls": [tool_call]},
        {"role": "tool", "tool_call_id": "call_1", "content": "no events"},
    ]


async def test_no_tools_means_no_tools_field(tmp_path: Path) -> None:
    # Arrange
    sent: list[dict[str, Any]] = []
    reply = completion({"role": "assistant", "content": "Quiet day."})
    llm = provider(tmp_path, [httpx2.Response(200, json=reply)], sent).open_session(
        system="s", tools=[]
    )
    llm.add_user_text("brief me")

    # Act
    result = await llm.complete()

    # Assert
    assert result.text == "Quiet day."
    assert "tools" not in sent[0]["body"]


@pytest.mark.parametrize(
    ("finish_reason", "refusal", "stop"),
    [("length", None, StopReason.MAX_TOKENS), ("stop", "no", StopReason.REFUSAL)],
)
async def test_stop_reasons(
    tmp_path: Path, finish_reason: str, refusal: str | None, stop: StopReason
) -> None:
    # Arrange
    message = {"role": "assistant", "content": "x", "refusal": refusal}
    reply = completion(message, finish_reason)
    llm = provider(tmp_path, [httpx2.Response(200, json=reply)], []).open_session(
        system="s", tools=[]
    )
    llm.add_user_text("hi")

    # Act
    result = await llm.complete()

    # Assert
    assert result.stop is stop


async def test_structured_output(tmp_path: Path) -> None:
    # Arrange
    sent: list[dict[str, Any]] = []
    reply = completion({"role": "assistant", "content": '{"decisions": []}'})
    llm = provider(tmp_path, [httpx2.Response(200, json=reply)], sent)

    # Act
    result = await llm.complete_structured(system="s", prompt="p", schema={"type": "object"})

    # Assert
    assert result.data == {"decisions": []}
    body = sent[0]["body"]
    assert body["response_format"]["type"] == "json_schema"
    assert body["messages"][0] == {"role": "system", "content": "s"}


async def test_structured_refusal_is_an_error(tmp_path: Path) -> None:
    # Arrange
    reply = completion({"role": "assistant", "content": None, "refusal": "could not comply"})
    llm = provider(tmp_path, [httpx2.Response(200, json=reply)], [])

    # Act & Assert
    with pytest.raises(LLMError, match="structured"):
        await llm.complete_structured(system="s", prompt="p", schema={"type": "object"})


async def test_server_down_is_an_llm_error(tmp_path: Path) -> None:
    # Arrange
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("connection refused")

    client = openai.AsyncOpenAI(
        base_url="http://127.0.0.1:3456/v1",
        api_key="x",
        max_retries=0,
        http_client=openai.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(refuse)),
    )
    llm = OpenAICompatibleProvider(settings_for(tmp_path), client).open_session(
        system="s", tools=[]
    )
    llm.add_user_text("hi")

    # Act & Assert
    with pytest.raises(LLMError, match="Could not reach"):
        await llm.complete()


def test_registered_and_defaults_to_local_ocp(tmp_path: Path) -> None:
    # Arrange
    settings = settings_for(tmp_path)

    # Act
    built = build_provider(settings, "openai_compatible")

    # Assert
    assert built.model == "claude-opus-5-5"
    assert settings.compat_base_url == "http://127.0.0.1:3456/v1"


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1:3456/v1/", "http://localhost:3456/v1", "https://llm.example/v1"],
)
def test_base_url_allowed_and_trailing_slash_stripped(tmp_path: Path, url: str) -> None:
    # Act
    settings = settings_for(tmp_path, compat_base_url=url)

    # Assert
    assert not settings.compat_base_url.endswith("/")


@pytest.mark.parametrize("url", ["http://192.168.1.5:3456/v1", "http://box.tail1234.ts.net/v1"])
def test_plain_http_only_to_this_machine(tmp_path: Path, url: str) -> None:
    # Act & Assert
    with pytest.raises(ValidationError, match="compat_base_url"):
        settings_for(tmp_path, compat_base_url=url)


async def test_a_screenshot_is_an_image_url_part(tmp_path: Path) -> None:
    # Arrange
    sent: list[dict[str, Any]] = []
    reply = completion({"role": "assistant", "content": "A login page."})
    llm = provider(tmp_path, [httpx2.Response(200, json=reply)], sent).open_session(
        system="s", tools=[]
    )
    llm.add_user_text("what is this?", ImageInput("image/png", "AAAA"))

    # Act
    await llm.complete()

    # Assert
    assert sent[0]["body"]["messages"][1]["content"] == [
        {"type": "text", "text": "what is this?"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
    ]


def answering_session(tmp_path: Path, sent: list[dict[str, Any]]) -> LLMSession:
    reply = completion({"role": "assistant", "content": "Playing."})
    llm = provider(tmp_path, [httpx2.Response(200, json=reply)], sent).open_session(
        system="s", tools=TOOLS
    )
    llm.add_user_text("play it")
    return llm


async def test_a_step_screenshot_follows_the_tool_messages(tmp_path: Path) -> None:
    # Arrange
    sent: list[dict[str, Any]] = []
    llm = answering_session(tmp_path, sent)
    llm.add_tool_outcomes([ToolOutcome("c1", "Clicked.", image=ImageInput("image/jpeg", "AAAA"))])

    # Act
    await llm.complete()

    # Assert
    tool, screen = sent[0]["body"]["messages"][2:]
    assert tool == {"role": "tool", "tool_call_id": "c1", "content": "Clicked."}
    assert screen == {
        "role": "user",
        "content": [
            {"type": "text", "text": "The screen after c1:"},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AAAA"}},
        ],
    }


def add_steps(llm: LLMSession, first: int, count: int) -> None:
    for step in range(first, first + count):
        llm.add_tool_outcomes(
            [ToolOutcome(f"c{step}", "Done.", image=ImageInput("image/jpeg", "AAAA"))]
        )


def step_screens(body: dict[str, Any]) -> list[dict[str, Any]]:
    """The image part, or the note that replaced it, of each step screenshot."""
    users = [m["content"] for m in body["messages"] if m["role"] == "user"][1:]
    return [parts[1] for parts in users]


async def test_step_screenshots_stay_until_the_limit(tmp_path: Path) -> None:
    # Arrange
    sent: list[dict[str, Any]] = []
    llm = answering_session(tmp_path, sent)
    add_steps(llm, 0, SCREENSHOT_LIMIT)

    # Act
    await llm.complete()

    # Assert
    screens = step_screens(sent[0]["body"])
    assert len(screens) == SCREENSHOT_LIMIT
    assert all(s["type"] == "image_url" for s in screens)


async def test_past_the_limit_old_screenshots_go_in_one_batch(tmp_path: Path) -> None:
    # Arrange
    sent: list[dict[str, Any]] = []
    llm = answering_session(tmp_path, sent)
    add_steps(llm, 0, SCREENSHOT_LIMIT + 1)

    # Act
    await llm.complete()

    # Assert
    screens = step_screens(sent[0]["body"])
    removed = {"type": "text", "text": SCREENSHOT_REMOVED}
    assert screens[:-SCREENSHOTS_KEPT] == [removed] * (SCREENSHOT_LIMIT + 1 - SCREENSHOTS_KEPT)
    assert all(s["type"] == "image_url" for s in screens[-SCREENSHOTS_KEPT:])


async def test_between_batches_each_request_extends_the_one_before(tmp_path: Path) -> None:
    # Arrange
    sent: list[dict[str, Any]] = []
    replies = [completion({"role": "assistant", "content": "Next."}) for _ in range(2)]
    llm = provider(tmp_path, [httpx2.Response(200, json=r) for r in replies], sent).open_session(
        system="s", tools=TOOLS
    )
    llm.add_user_text("play it")
    add_steps(llm, 0, SCREENSHOT_LIMIT - 1)
    await llm.complete()
    add_steps(llm, SCREENSHOT_LIMIT - 1, 1)

    # Act
    await llm.complete()

    # Assert
    before, after = (s["body"]["messages"] for s in sent)
    assert after[: len(before)] == before


# OCP refuses a body over CLAUDE_MAX_BODY_SIZE characters with a 413.
OCP_BODY_LIMIT = 5_242_880


def image_parts(body: dict[str, Any]) -> list[str]:
    """The data URL of every image still in the request, oldest first."""
    return [
        part["image_url"]["url"]
        for message in body["messages"]
        if isinstance(message["content"], list)
        for part in message["content"]
        if part["type"] == "image_url"
    ]


def screen(tag: str, chars: int) -> ImageInput:
    return ImageInput("image/jpeg", tag + "A" * (chars - len(tag)))


async def test_screenshots_are_counted_one_by_one(tmp_path: Path) -> None:
    # Arrange: every turn is two steps, so two screenshots in one message.
    sent: list[dict[str, Any]] = []
    llm = answering_session(tmp_path, sent)
    for turn in range(SCREENSHOT_LIMIT // 2 + 1):
        llm.add_tool_outcomes(
            [
                ToolOutcome(f"a{turn}", "Clicked.", image=ImageInput("image/jpeg", "AAAA")),
                ToolOutcome(f"b{turn}", "Typed.", image=ImageInput("image/jpeg", "AAAA")),
            ]
        )

    # Act
    await llm.complete()

    # Assert
    assert len(image_parts(sent[0]["body"])) == SCREENSHOTS_KEPT


async def test_a_long_task_with_large_screenshots_stays_under_the_body_limit(
    tmp_path: Path,
) -> None:
    # Arrange: the task that failed with "Request body too large": 13 screenshots
    # of a busy screen (about 400,000 characters each) over 9 turns, under the
    # image limit but over OCP's 5,242,880 characters.
    sent: list[dict[str, Any]] = []
    llm = answering_session(tmp_path, sent)
    turns = [1, 2, 2, 1, 2, 1, 2, 1, 1]
    for turn, steps in enumerate(turns):
        llm.add_tool_outcomes(
            [
                ToolOutcome(f"c{turn}-{step}", "Done.", image=screen(f"t{turn}s{step}", 400_000))
                for step in range(steps)
            ]
        )

    # Act
    await llm.complete()

    # Assert
    body = sent[0]["body"]
    assert sum(turns) <= SCREENSHOT_LIMIT + 1
    assert len(json.dumps(body)) <= OCP_BODY_LIMIT
    images = image_parts(body)
    assert len(images) == SCREENSHOTS_KEPT
    assert images[-1].startswith("data:image/jpeg;base64,t8s0")


async def test_the_users_window_is_cleared_before_the_latest_step(tmp_path: Path) -> None:
    # Arrange: a fill question with a capture of the user's window, then a step.
    sent: list[dict[str, Any]] = []
    reply = completion({"role": "assistant", "content": "Filled."})
    llm = provider(
        tmp_path, [httpx2.Response(200, json=reply)], sent, compat_max_request_chars=100_000
    ).open_session(system="s", tools=TOOLS)
    llm.add_user_text("fill this in", screen("window", 60_000))
    llm.add_tool_outcomes([ToolOutcome("c1", "Clicked.", image=screen("step", 60_000))])

    # Act
    await llm.complete()

    # Assert
    body = sent[0]["body"]
    assert len(json.dumps(body)) <= 100_000
    assert body["messages"][1]["content"][1] == {"type": "text", "text": SCREENSHOT_REMOVED}
    assert image_parts(body) == ["data:image/jpeg;base64,step" + "A" * 59_996]


async def test_old_tool_results_are_cleared_when_there_are_no_images_left(
    tmp_path: Path,
) -> None:
    # Arrange: a long follow-up conversation whose old answers read a lot.
    sent: list[dict[str, Any]] = []
    reply = completion({"role": "assistant", "content": "Done."})
    llm = provider(
        tmp_path, [httpx2.Response(200, json=reply)], sent, compat_max_request_chars=100_000
    ).open_session(system="s", tools=TOOLS)
    llm.add_user_text("what's on this week?")
    llm.add_tool_outcomes([ToolOutcome("c1", "event " * 12_000)])
    llm.add_user_text("and next week?")
    llm.add_tool_outcomes([ToolOutcome("c2", "event " * 6_000)])

    # Act
    await llm.complete()

    # Assert
    tools = [m["content"] for m in sent[0]["body"]["messages"] if m["role"] == "tool"]
    assert tools == [TOOL_RESULT_REMOVED, "event " * 6_000]
    assert len(json.dumps(sent[0]["body"])) <= 100_000


async def test_a_request_that_cannot_fit_is_not_sent(tmp_path: Path) -> None:
    # Arrange
    sent: list[dict[str, Any]] = []
    llm = provider(tmp_path, [], sent, compat_max_request_chars=100_000).open_session(
        system="s", tools=TOOLS
    )
    llm.add_user_text("fill this in", screen("window", 150_000))

    # Act & Assert
    with pytest.raises(LLMError, match="new question"):
        await llm.complete()
    assert sent == []


async def test_another_device_goes_on_with_the_same_transcript(tmp_path: Path) -> None:
    # Arrange
    sent: list[dict[str, Any]] = []
    call = {"id": "c", "type": "function", "function": {"name": "f", "arguments": "{}"}}
    asks = completion({"role": "assistant", "content": None, "tool_calls": [call]}, "tool_calls")
    here = provider(tmp_path, [httpx2.Response(200, json=asks)], sent).open_session(
        system="here", tools=TOOLS
    )
    here.add_user_text("tomorrow?", ImageInput("image/jpeg", "PICTURE"))
    await here.complete()
    here.add_tool_outcomes([ToolOutcome("c", "x" * 100_000)])
    over_the_line = json.loads(json.dumps(here.transcript()))
    done = completion({"role": "assistant", "content": "Yes."})
    there = provider(
        tmp_path, [httpx2.Response(200, json=done)], sent, compat_max_request_chars=100_000
    ).open_session(system="there", tools=[])

    # Act
    there.resume(over_the_line)
    there.add_user_text("and then?")
    await there.complete()

    # Assert
    system, first, asked, result, followup = sent[1]["body"]["messages"]
    assert system == {"role": "system", "content": "there"}
    assert first["content"][1] == {"type": "text", "text": PICTURE_ELSEWHERE}
    assert asked["tool_calls"] == [call]
    # Still known to be an old result, so it can go to keep the request short enough.
    assert result["content"] == TOOL_RESULT_REMOVED
    assert followup["content"] == "and then?"
    assert "PICTURE" not in json.dumps(over_the_line)
