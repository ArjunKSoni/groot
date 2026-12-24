"""ChatGPT plan adapter: OpenAI models on the user's ChatGPT subscription, no API key.

Signed in with `groot chatgpt-login` (llm/chatgpt_auth.py). Requests go to the
public Responses API with the plan's access token, under the plan rules: every
request streams, nothing is stored on OpenAI's side (`store: false`), so there
is no `previous_response_id` and the session keeps the whole transcript itself,
replaying the model's output items unchanged (reasoning included, encrypted).
Holding the transcript also lets old step screenshots go in batches, as the
OpenAI-compatible adapter does.
"""

import hashlib
import json
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any, cast

import openai
from openai.types.responses import (
    FunctionToolParam,
    Response,
    ResponseFunctionCallOutputItemListParam,
    ResponseIncludable,
    ResponseInputItemParam,
    ResponseInputMessageContentListParam,
    ResponseTextConfigParam,
)
from openai.types.shared_params import Reasoning

from groot.config import Effort, Settings
from groot.errors import AuthError, LLMError
from groot.llm.base import (
    SCREENSHOT_LIMIT,
    SCREENSHOT_REMOVED,
    SCREENSHOTS_KEPT,
    BaseLLMProvider,
    ImageInput,
    LLMSession,
    ModelTurn,
    StructuredResult,
    TextSink,
    ToolOutcome,
    ToolSpec,
)
from groot.llm.chatgpt_auth import LOGIN_HINT, RESOURCE, ChatGPTTokens
from groot.llm.openai import mapped_errors, response_usage, to_model_turn, to_tool_param

SERVICE = "ChatGPT"
PLAN_LIMIT_CODE = "subscription_sharing_usage_limit_exceeded"
PLAN_LIMIT = (
    "Your ChatGPT plan's usage limit is reached (it is shared with ChatGPT and Codex). "
    "See https://chatgpt.com/settings/usage."
)
# Reasoning comes back encrypted so it can be replayed without being stored.
INCLUDE: list[ResponseIncludable] = ["reasoning.encrypted_content"]


class ChatGPTProvider(BaseLLMProvider):
    name = "chatgpt"
    model_setting = "chatgpt_model"
    # The models OpenAI's Sign in with ChatGPT guide names, for when the plan can't be asked.
    known_models = ("gpt-6.2-sol", "gpt-6.1-sol")

    @classmethod
    async def list_models(cls, settings: Settings) -> list[str]:
        """The models the signed-in plan offers, in the plan's own order."""
        provider = cls(settings)
        async with provider.client():
            return await provider.plan_models()

    def __init__(
        self,
        settings: Settings,
        client: openai.AsyncOpenAI | None = None,
        tokens: ChatGPTTokens | None = None,
    ) -> None:
        super().__init__(settings)
        self._client = client
        self._tokens = tokens or ChatGPTTokens(settings.chatgpt_auth_path)

    @property
    def model(self) -> str:
        return self.settings.chatgpt_model

    def client(self) -> openai.AsyncOpenAI:
        """One client for the process. It asks the token store before every
        request, so the hourly access token renews without a new client."""
        if self._client is None:
            self._client = openai.AsyncOpenAI(
                api_key=self._tokens.access_token, base_url=RESOURCE, max_retries=0
            )
        return self._client

    async def plan_models(self) -> list[str]:
        """The plan's catalog at /models names each model by `slug`. Only those
        it marks `visibility: list` are meant to be offered; the rest are internal."""
        with mapped_errors(SERVICE, credentials_hint=LOGIN_HINT), _plan_errors():
            catalog = await self.client().get("/models", cast_to=object)
        models = catalog.get("models") if isinstance(catalog, dict) else None
        if not isinstance(models, list):
            raise LLMError(f"{SERVICE} sent a model list Groot could not read.")
        return [
            model["slug"]
            for model in models
            if isinstance(model, dict)
            and isinstance(model.get("slug"), str)
            and model.get("visibility") == "list"
            and model.get("supported_in_api", True)
        ]

    def open_session(
        self, *, system: str, tools: Sequence[ToolSpec], effort: Effort | None = None
    ) -> LLMSession:
        return ChatGPTSession(
            self, system=system, tools=[to_tool_param(t) for t in tools], effort=effort
        )

    async def complete_structured(
        self, *, system: str, prompt: str, schema: dict[str, Any]
    ) -> StructuredResult:
        text_config: ResponseTextConfigParam = {
            "format": {"type": "json_schema", "name": "result", "schema": schema, "strict": True}
        }
        response = await self.create(
            instructions=system,
            input=[{"role": "user", "content": prompt}],
            tools=[],
            text=text_config,
        )
        try:
            data: dict[str, Any] = json.loads(response.output_text)
        except json.JSONDecodeError as exc:
            raise LLMError("The model's structured reply was not valid JSON.") from exc
        return StructuredResult(data=data, usage=response_usage(response))

    async def create(
        self,
        *,
        instructions: str,
        input: list[ResponseInputItemParam],
        tools: list[FunctionToolParam],
        text: ResponseTextConfigParam | None = None,
        effort: Effort | None = None,
        on_text: TextSink | None = None,
    ) -> Response:
        """Stream one request and return the finished response; `on_text`
        gets the reply's text as it arrives.

        A response that stopped early (`response.incomplete`) is returned for
        the caller to map; a failed or broken stream is an LLMError.
        """
        reasoning: Reasoning = {"effort": effort or self.settings.effort}
        key = cache_key(instructions, tools)
        with mapped_errors(SERVICE, credentials_hint=LOGIN_HINT), _plan_errors():
            stream = await self.client().responses.create(
                model=self.model,
                instructions=instructions,
                input=input,
                tools=tools or openai.omit,
                reasoning=reasoning,
                include=INCLUDE,
                text=openai.omit if text is None else text,
                store=False,
                stream=True,
                prompt_cache_key=key,
                # The plan's backend reuses its cache only within a session.
                extra_headers={"session_id": key},
            )
            async for event in stream:
                if event.type == "response.output_text.delta" and on_text is not None:
                    on_text(event.delta)
                if event.type in ("response.completed", "response.incomplete"):
                    return event.response
                if event.type == "response.failed":
                    error = event.response.error
                    raise LLMError(f"{SERVICE} failed: {error.message if error else 'unknown'}")
                if event.type == "error":
                    if event.code == PLAN_LIMIT_CODE:
                        raise LLMError(PLAN_LIMIT)
                    raise LLMError(f"{SERVICE} error: {event.message}")
        raise LLMError(f"The {SERVICE} reply was cut off; try again.")


def cache_key(instructions: str, tools: Sequence[FunctionToolParam]) -> str:
    """The same for every request that starts with these instructions and
    tools, so they go where that prefix is already cached: a new conversation
    reads its system prompt and tools from the cache instead of from scratch.
    Only a hash leaves the Mac, of text the request carries anyway."""
    names = ",".join(tool["name"] for tool in tools)
    return "groot-" + hashlib.sha256(f"{instructions}\n{names}".encode()).hexdigest()[:32]


@contextmanager
def _plan_errors() -> Iterator[None]:
    """Signed out, or the plan's usage limit (not a short rate limit): say so
    plainly. Errors sent inside the stream carry no status code: they become
    LLMErrors too. Everything else is left to `mapped_errors`."""
    try:
        yield
    except AuthError as exc:
        raise LLMError(str(exc)) from exc
    except openai.RateLimitError as exc:
        if exc.code == PLAN_LIMIT_CODE:
            raise LLMError(PLAN_LIMIT) from exc
        raise
    except openai.APIError as exc:
        if isinstance(exc, openai.APIStatusError | openai.APIConnectionError):
            raise
        raise LLMError(f"{SERVICE} error: {exc.message}") from exc


class ChatGPTSession(LLMSession):
    def __init__(
        self,
        provider: ChatGPTProvider,
        *,
        system: str,
        tools: list[FunctionToolParam],
        effort: Effort | None = None,
    ) -> None:
        self._provider = provider
        self._effort = effort
        self._system = system
        self._tools = tools
        self._input: list[ResponseInputItemParam] = []
        # One callable per image still in the transcript, oldest first: each
        # turns its image into a short note.
        self._images: list[Callable[[], None]] = []

    def add_user_text(self, text: str, image: ImageInput | None = None) -> None:
        if image is None:
            self._input.append({"role": "user", "content": text})
            return
        parts: ResponseInputMessageContentListParam = [
            {"type": "input_text", "text": text},
            {"type": "input_image", "image_url": image.data_url, "detail": "auto"},
        ]
        self._input.append({"role": "user", "content": parts})
        self._images.append(_clearer(parts, 1))
        self._drop_old_images()

    def add_tool_outcomes(self, outcomes: Sequence[ToolOutcome]) -> None:
        for outcome in outcomes:
            content = f"Error: {outcome.content}" if outcome.is_error else outcome.content
            output: str | ResponseFunctionCallOutputItemListParam = content
            if outcome.image is not None:
                parts: ResponseFunctionCallOutputItemListParam = [
                    {"type": "input_image", "image_url": outcome.image.data_url, "detail": "auto"},
                    {"type": "input_text", "text": content},
                ]
                self._images.append(_clearer(parts, 0))
                output = parts
            self._input.append(
                {"type": "function_call_output", "call_id": outcome.call_id, "output": output}
            )
        self._drop_old_images()

    def _drop_old_images(self) -> None:
        """Past the limit, all but the latest few images become a note, in one
        go, so between batches each request only extends the one before it."""
        if len(self._images) > SCREENSHOT_LIMIT:
            count = len(self._images) - SCREENSHOTS_KEPT
            for clear in self._images[:count]:
                clear()
            del self._images[:count]

    async def complete(self, on_text: TextSink | None = None) -> ModelTurn:
        response = await self._provider.create(
            instructions=self._system,
            input=self._input,
            tools=self._tools,
            effort=self._effort,
            on_text=on_text,
        )
        # Replayed unchanged next turn: messages, tool calls and reasoning.
        self._input.extend(
            cast(ResponseInputItemParam, item.model_dump(exclude_none=True))
            for item in response.output
        )
        return to_model_turn(response)


def _clearer(parts: list[Any], index: int) -> Callable[[], None]:
    """Turns the image at `index` into a note, valid in a message and in a tool output."""

    def clear() -> None:
        parts[index] = {"type": "input_text", "text": SCREENSHOT_REMOVED}

    return clear
