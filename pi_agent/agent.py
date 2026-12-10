"""The agent loop: Claude via the Messages API, with on-device tools.

The loop runs on the Pi itself so tool calls (haptics, battery, volume) are
local and fast. Each spoken turn is one call to `Agent.ask`.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

import anthropic

from .tools import DeviceTools

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are a pocket voice assistant living inside a modified iPod. The person talks \
to you by holding the centre button, and your replies are spoken aloud through a \
small speaker.

Keep replies short and conversational: one to three sentences unless asked for \
more. Write plain sentences only, with no markdown, lists, emoji or code, because \
everything you write is read out by a text-to-speech engine.

You can check the battery, the time, set the volume, control music and trigger \
haptic feedback with your tools. Use them when they help; don't narrate that you are using them."""

MAX_TOOL_ROUNDS = 8


class Agent:
    def __init__(
        self,
        tools: DeviceTools,
        model: str = "claude-haiku-5-5",
        effort: str = "low",
        idle_reset_s: int = 300,
        client: Any | None = None,
        provider: str = "anthropic",
        api_key: str = "",
        openrouter_provider: str = "",
    ) -> None:
        self.openrouter_provider = openrouter_provider
        self.provider = provider
        self.client = client or make_client(provider, api_key)
        self.tools = tools
        self.model = model
        self.effort = effort
        self.idle_reset_s = idle_reset_s
        self.messages: list[Any] = []
        self._last_turn = 0.0

    def reset(self) -> None:
        self.messages = []

    def _create(self) -> Any:
        common = dict(
            model=self.model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            tools=self.tools.definitions,
            messages=self.messages,
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort},
            cache_control={"type": "ephemeral"},
        )
        if self.provider == "openrouter":
            # OpenRouter speaks the Messages API but not Anthropic beta headers.
            extra = {}
            if self.openrouter_provider:
                # Pin the upstream provider (e.g. amazon-bedrock/eu-west-1), no fallbacks.
                extra["extra_body"] = {
                    "provider": {"order": [self.openrouter_provider], "allow_fallbacks": False}
                }
            return self.client.messages.create(**common, **extra)
        return self.client.beta.messages.create(
            **common,
            # On a policy decline, the API retries on a fallback model in the same call.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )

    def ask(self, text: str, on_tool: Callable[[str, dict[str, Any]], None] | None = None) -> str:
        """Send one user turn, run any tool calls, and return the reply text.

        on_tool(name, input) is called before each tool runs (the screen shows it)."""
        if self.messages and time.monotonic() - self._last_turn > self.idle_reset_s:
            log.info("idle for a while, starting a fresh conversation")
            self.reset()
        self._last_turn = time.monotonic()

        self.messages.append({"role": "user", "content": text})

        for _ in range(MAX_TOOL_ROUNDS):
            response = self._create()
            # Append the full content (thinking blocks included) unchanged.
            self.messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "refusal":
                return "Sorry, I can't help with that one."
            if response.stop_reason == "pause_turn":
                continue
            if response.stop_reason != "tool_use":
                if response.stop_reason == "max_tokens":
                    log.warning("reply hit max_tokens")
                return _text_of(response.content)

            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                if on_tool is not None:
                    on_tool(block.name, block.input)
                output, is_error = self.tools.run(block.name, block.input)
                log.info("tool %s(%s) -> %s", block.name, block.input, output)
                results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": output, "is_error": is_error}
                )
            # All results go back in one user message.
            self.messages.append({"role": "user", "content": results})

        self.reset()  # don't leave a half-finished tool exchange in the history
        return "Sorry, that took too many steps. Try asking another way."


OPENROUTER_BASE_URL = "https://openrouter.ai/api"


def make_client(provider: str, api_key: str = "") -> Any:
    if provider == "openrouter":
        if not api_key:
            raise SystemExit("PI_AGENT_PROVIDER is openrouter but OPENROUTER_API_KEY is not set.")
        # OpenRouter takes the key as a bearer token; the SDK appends /v1/messages.
        return anthropic.Anthropic(base_url=OPENROUTER_BASE_URL, auth_token=api_key, api_key=None)
    return anthropic.Anthropic()


def _text_of(content: list[Any]) -> str:
    return " ".join(b.text for b in content if getattr(b, "type", None) == "text").strip()
