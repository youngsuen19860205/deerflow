"""Tests for the VARouter class."""

import json
from unittest.mock import MagicMock, patch

import pytest

from deerflow.va.router.router import VARouter


def _make_state(query: str, messages: list | None = None) -> dict:
    from langchain_core.messages import HumanMessage

    msgs = messages or [HumanMessage(content=query)]
    return {
        "messages": msgs,
        "memory_snapshot": {},
        "user_profile": {},
    }


def _mock_llm_response(content: str):
    """Create a mock LLM that returns the given content string."""
    mock_model = MagicMock()
    mock_response = MagicMock()
    mock_response.content = content
    mock_model.invoke.return_value = mock_response
    return mock_model


_WEATHER_JSON = json.dumps({
    "intent": "QUICK_CMD",
    "sub_intent": "WEATHER",
    "sub_intents": [],
    "confidence": 0.95,
    "slots": {"location": "北京", "date": "today"},
    "missing_slots": [],
    "clarification_needed": False,
    "clarification_question": "",
    "ambiguity_type": "",
    "no_capability_reason": "",
})

_CHITCHAT_JSON = json.dumps({
    "intent": "CHITCHAT",
    "sub_intent": "",
    "sub_intents": [],
    "confidence": 0.9,
    "slots": {},
    "missing_slots": [],
    "clarification_needed": False,
    "clarification_question": "",
    "ambiguity_type": "",
    "no_capability_reason": "",
})

_CLARIFICATION_JSON = json.dumps({
    "intent": "KNOWLEDGE_QA",
    "sub_intent": "",
    "sub_intents": [],
    "confidence": 0.6,
    "slots": {},
    "missing_slots": [],
    "clarification_needed": True,
    "clarification_question": "您指的'他'是谁？",
    "ambiguity_type": "指代不明",
    "no_capability_reason": "",
})

_NO_CAPABILITY_JSON = json.dumps({
    "intent": "NO_CAPABILITY",
    "sub_intent": "",
    "sub_intents": [],
    "confidence": 0.99,
    "slots": {},
    "missing_slots": [],
    "clarification_needed": False,
    "clarification_question": "",
    "ambiguity_type": "",
    "no_capability_reason": "该功能不在支持范围内",
})

_SLOTS_JSON = json.dumps({
    "intent": "QUICK_CMD",
    "sub_intent": "CALL",
    "sub_intents": [],
    "confidence": 0.95,
    "slots": {"contact_name": "妈妈", "call_type": "voice"},
    "missing_slots": ["phone_number"],
    "clarification_needed": False,
    "clarification_question": "",
    "ambiguity_type": "",
    "no_capability_reason": "",
})


class TestVARouter:
    def test_route_weather_intent(self):
        with patch("deerflow.va.router.router.create_chat_model") as mock_factory:
            mock_factory.return_value = _mock_llm_response(_WEATHER_JSON)
            router = VARouter()
            result = router.route(_make_state("北京今天天气怎么样"))

        assert result["router_result"]["intent"] == "QUICK_CMD"
        assert result["router_result"]["sub_intent"] == "WEATHER"
        assert result["session_phase"] == "planning"
        assert result["intent_locked"] is True
        assert result["last_intent"] == "QUICK_CMD"

    def test_route_chitchat(self):
        with patch("deerflow.va.router.router.create_chat_model") as mock_factory:
            mock_factory.return_value = _mock_llm_response(_CHITCHAT_JSON)
            router = VARouter()
            result = router.route(_make_state("你好啊"))

        assert result["router_result"]["intent"] == "CHITCHAT"
        assert result["session_phase"] == "planning"
        assert result["intent_locked"] is True

    def test_route_clarification_needed(self):
        with patch("deerflow.va.router.router.create_chat_model") as mock_factory:
            mock_factory.return_value = _mock_llm_response(_CLARIFICATION_JSON)
            router = VARouter()
            result = router.route(_make_state("他今年多大了？"))

        assert result["router_result"]["clarification_needed"] is True
        assert result["session_phase"] == "clarifying"
        assert result["intent_locked"] is False

    def test_route_no_capability(self):
        with patch("deerflow.va.router.router.create_chat_model") as mock_factory:
            mock_factory.return_value = _mock_llm_response(_NO_CAPABILITY_JSON)
            router = VARouter()
            result = router.route(_make_state("帮我订外卖"))

        assert result["router_result"]["intent"] == "NO_CAPABILITY"
        assert result["session_phase"] == "done"
        assert result["intent_locked"] is False

    def test_router_extracts_slots(self):
        with patch("deerflow.va.router.router.create_chat_model") as mock_factory:
            mock_factory.return_value = _mock_llm_response(_SLOTS_JSON)
            router = VARouter()
            result = router.route(_make_state("帮我打电话给妈妈"))

        slots = result["router_result"]["slots"]
        assert slots.get("contact_name") == "妈妈"
        assert slots.get("call_type") == "voice"

    def test_router_handles_markdown_wrapped_json(self):
        wrapped = f"```json\n{_WEATHER_JSON}\n```"
        with patch("deerflow.va.router.router.create_chat_model") as mock_factory:
            mock_factory.return_value = _mock_llm_response(wrapped)
            router = VARouter()
            result = router.route(_make_state("北京天气"))

        assert result["router_result"]["intent"] == "QUICK_CMD"

    def test_router_falls_back_on_llm_error(self):
        mock_model = MagicMock()
        mock_model.invoke.side_effect = RuntimeError("LLM unavailable")
        with patch("deerflow.va.router.router.create_chat_model", return_value=mock_model):
            router = VARouter()
            result = router.route(_make_state("hello"))

        # Should fall back to default CHITCHAT result without raising
        assert "router_result" in result
        assert result["router_result"]["intent"] == "CHITCHAT"
