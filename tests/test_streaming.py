"""Text held back at the start of an answer, so an early failure can still be retried unheard."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.components import conversation
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import chat_session, intent

from custom_components.assist_retry.const import DOMAIN, HOLD_CHARS

from .conftest import _Entry


class StreamingAgent(conversation.AbstractConversationAgent):
    """Streams `chunks` into the active chat log; raises after `fail_after` chunks while fail > 0."""

    def __init__(self, hass: HomeAssistant, name: str, chunks: list[str], fail_after: int | None = None) -> None:
        self.hass = hass
        self.name = name
        self.chunks = chunks
        self.fail_after = fail_after
        self.fail = 0
        self.calls = 0

    @property
    def supported_languages(self):
        return "*"

    async def async_process(self, user_input: conversation.ConversationInput) -> conversation.ConversationResult:
        self.calls += 1
        failing = self.fail > 0
        if failing:
            self.fail -= 1

        async def stream() -> AsyncIterator[dict]:
            yield {"role": "assistant"}
            for n, chunk in enumerate(self.chunks):
                if failing and n == self.fail_after:
                    raise HomeAssistantError("high demand")
                yield {"content": chunk}

        with (
            chat_session.async_get_chat_session(self.hass, user_input.conversation_id) as session,
            conversation.async_get_chat_log(self.hass, session, user_input) as chat_log,
        ):
            async for _ in chat_log.async_add_delta_content_stream(self.name, stream()):
                pass
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech("".join(self.chunks))
            return conversation.ConversationResult(response=response, conversation_id=session.conversation_id)


async def _setup(hass: HomeAssistant, **options) -> str:
    data = {"agent": "primary", "retries": 0, **options}
    entry = MockConfigEntry(domain=DOMAIN, data=data, title="Test (with retry)")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return next(e for e in hass.states.async_entity_ids("conversation") if e != "conversation.home_assistant")


async def _ask_streamed(hass: HomeAssistant, entity_id: str) -> tuple[conversation.ConversationResult, str]:
    """Ask with a listener on the chat log, as the voice pipeline does; return what it heard."""
    heard: list[str] = []
    context = Context()
    user_input = conversation.ConversationInput(
        text="forecast?", context=context, conversation_id=None, device_id=None,
        satellite_id=None, language="en", agent_id=entity_id,
    )
    with (
        chat_session.async_get_chat_session(hass, None) as session,
        conversation.async_get_chat_log(hass, session, user_input) as chat_log,
    ):
        chat_log.delta_listener = lambda log, delta: heard.append(delta.get("content") or "")
        result = await conversation.async_converse(
            hass, "forecast?", session.conversation_id, context, agent_id=entity_id
        )
    return result, "".join(heard)


@pytest.fixture
def streamers(hass: HomeAssistant, agents):
    made = {}
    for name, chunks in (("primary", ["Cloud", "y on Saturday, high 51. ", "Low 27 overnight, dry."]), ("backup", ["Backup: cloudy Saturday, high 51, low 27, no rain expected."])):
        agent = StreamingAgent(hass, name, chunks, fail_after=1)
        conversation.async_set_agent(hass, _Entry(name), agent)
        made[name] = agent
    return made


async def test_early_failure_falls_back_unheard(hass: HomeAssistant, streamers) -> None:
    """A failure after the first word goes to the fallback, and the first word is never heard."""
    entity_id = await _setup(hass, fallback_agents=["backup"])
    streamers["primary"].fail = 1
    result, heard = await _ask_streamed(hass, entity_id)
    assert result.response.response_type != intent.IntentResponseType.ERROR
    assert streamers["backup"].calls == 1
    assert heard == "Backup: cloudy Saturday, high 51, low 27, no rain expected."


async def test_short_answer_reaches_listener(hass: HomeAssistant, streamers) -> None:
    """An answer shorter than the hold is still passed on in full when it succeeds."""
    streamers["primary"].chunks = ["OK."]
    entity_id = await _setup(hass)
    _, heard = await _ask_streamed(hass, entity_id)
    assert heard == "OK."


async def test_failure_after_speaking_is_not_retried(hass: HomeAssistant, streamers) -> None:
    """Once more than the hold has gone out, a failure is passed through, as before."""
    long = "x" * (HOLD_CHARS + 5)
    streamers["primary"].chunks = [long, "more"]
    entity_id = await _setup(hass, fallback_agents=["backup"])
    streamers["primary"].fail = 1
    result, heard = await _ask_streamed(hass, entity_id)
    assert result.response.response_type == intent.IntentResponseType.ERROR
    assert heard == long
    assert streamers["backup"].calls == 0
