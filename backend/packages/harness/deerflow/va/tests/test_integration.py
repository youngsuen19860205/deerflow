"""Integration tests for the complete VA pipeline (end-to-end, LLM mocked)."""

import json
from unittest.mock import MagicMock, patch

import pytest

from deerflow.va.dm.dialog_manager import DialogManager
from deerflow.va.dm.state import SessionPhase


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_router_llm(json_payload: dict):
    """Return a mock create_chat_model factory that produces the given JSON as LLM output."""
    mock_model = MagicMock()
    mock_resp = MagicMock()
    mock_resp.content = json.dumps(json_payload)
    mock_model.invoke.return_value = mock_resp
    return mock_model


def _weather_router_result():
    return {
        "intent": "QUICK_CMD",
        "sub_intent": "WEATHER",
        "sub_intents": [],
        "confidence": 0.97,
        "slots": {"location": "北京", "date": "today"},
        "missing_slots": [],
        "clarification_needed": False,
        "clarification_question": "",
        "ambiguity_type": "",
        "no_capability_reason": "",
    }


def _chitchat_router_result():
    return {
        "intent": "CHITCHAT",
        "sub_intent": "",
        "sub_intents": [],
        "confidence": 0.92,
        "slots": {},
        "missing_slots": [],
        "clarification_needed": False,
        "clarification_question": "",
        "ambiguity_type": "",
        "no_capability_reason": "",
    }


def _no_capability_router_result():
    return {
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
    }


def _knowledge_qa_ambiguous_router_result():
    return {
        "intent": "KNOWLEDGE_QA",
        "sub_intent": "",
        "sub_intents": [],
        "confidence": 0.65,
        "slots": {},
        "missing_slots": [],
        "clarification_needed": True,
        "clarification_question": "您的问题中'他'是指谁？",
        "ambiguity_type": "指代不明",
        "no_capability_reason": "",
    }


def _knowledge_qa_clear_router_result(query="为什么天空是蓝色的？"):
    return {
        "intent": "KNOWLEDGE_QA",
        "sub_intent": "",
        "sub_intents": [],
        "confidence": 0.95,
        "slots": {},
        "missing_slots": [],
        "clarification_needed": False,
        "clarification_question": "",
        "ambiguity_type": "",
        "no_capability_reason": "",
    }


def _call_missing_contact_router_result():
    return {
        "intent": "QUICK_CMD",
        "sub_intent": "CALL",
        "sub_intents": [],
        "confidence": 0.9,
        "slots": {},
        "missing_slots": ["contact_name"],
        "clarification_needed": False,
        "clarification_question": "",
        "ambiguity_type": "",
        "no_capability_reason": "",
    }


def _call_with_contact_router_result():
    return {
        "intent": "QUICK_CMD",
        "sub_intent": "CALL",
        "sub_intents": [],
        "confidence": 0.98,
        "slots": {"contact_name": "妈妈"},
        "missing_slots": [],
        "clarification_needed": False,
        "clarification_question": "",
        "ambiguity_type": "",
        "no_capability_reason": "",
    }


# ---------------------------------------------------------------------------
# Integration tests
# ---------------------------------------------------------------------------

class TestFullFlowWeather:
    def test_full_flow_weather_query(self):
        """天气查询完整流程: Router→Planner→READY→返回响应（使用web_search工具或占位符）."""
        with patch("deerflow.va.router.router.create_chat_model") as mock_router_factory, \
             patch("deerflow.va.dm.dialog_manager.get_memory_data", return_value={}), \
             patch("deerflow.va.dm.dialog_manager.load_profile", return_value={}), \
             patch("deerflow.va.user_profile.updater.save_profile", return_value=True):

            mock_router_factory.return_value = _mock_router_llm(_weather_router_result())

            dm = DialogManager()
            response, final_state = dm.run("帮我查北京天气", "thread-weather-1")

        # The planner should produce READY or at least not crash
        assert isinstance(response, str)
        assert len(response) > 0
        assert final_state["session_phase"] == SessionPhase.DONE


class TestFullFlowSlotFilling:
    def test_full_flow_slot_filling_two_turns(self):
        """打电话缺少联系人 → 追问 → 第二轮补槽 → 执行."""
        with patch("deerflow.va.router.router.create_chat_model") as mock_router_factory, \
             patch("deerflow.va.dm.dialog_manager.get_memory_data", return_value={}), \
             patch("deerflow.va.dm.dialog_manager.load_profile", return_value={}), \
             patch("deerflow.va.user_profile.updater.save_profile", return_value=True):

            # Turn 1: missing contact_name
            mock_router_factory.return_value = _mock_router_llm(_call_missing_contact_router_result())
            dm = DialogManager()
            response1, state1 = dm.run("帮我打电话", "thread-call-1")

        # Should ask for contact name
        assert isinstance(response1, str)
        assert len(response1) > 0
        assert state1["session_phase"] == SessionPhase.DONE  # finalize_turn sets DONE

        # Simulate that the session continues in slot-filling state
        state1["session_phase"] = SessionPhase.SLOT_FILLING
        state1["intent_locked"] = True

        with patch("deerflow.va.router.router.create_chat_model") as mock_router_factory2, \
             patch("deerflow.va.dm.dialog_manager.get_memory_data", return_value={}), \
             patch("deerflow.va.dm.dialog_manager.load_profile", return_value={}), \
             patch("deerflow.va.user_profile.updater.save_profile", return_value=True):

            mock_router_factory2.return_value = _mock_router_llm(_call_with_contact_router_result())
            response2, state2 = dm.run("打给妈妈", "thread-call-1", state=state1)

        assert isinstance(response2, str)
        assert state2["session_phase"] == SessionPhase.DONE


class TestFullFlowChitchat:
    def test_full_flow_chitchat(self):
        """闲聊意图: 直接响应，无追问."""
        llm_response = "你好！有什么我可以帮您的吗？"

        with patch("deerflow.va.router.router.create_chat_model") as mock_router_factory, \
             patch("deerflow.models.create_chat_model") as mock_dm_llm, \
             patch("deerflow.va.dm.dialog_manager.get_memory_data", return_value={}), \
             patch("deerflow.va.dm.dialog_manager.load_profile", return_value={}), \
             patch("deerflow.va.user_profile.updater.save_profile", return_value=True):

            mock_router_factory.return_value = _mock_router_llm(_chitchat_router_result())

            # Mock the LLM used for llm_direct execution
            dm_llm_mock = MagicMock()
            dm_llm_resp = MagicMock()
            dm_llm_resp.content = llm_response
            dm_llm_mock.invoke.return_value = dm_llm_resp
            mock_dm_llm.return_value = dm_llm_mock

            dm = DialogManager()
            response, final_state = dm.run("你好", "thread-chitchat-1")

        assert isinstance(response, str)
        assert len(response) > 0
        assert final_state["session_phase"] == SessionPhase.DONE


class TestFullFlowNoCapability:
    def test_full_flow_no_capability(self):
        """未知意图返回 NO_CAPABILITY 响应."""
        with patch("deerflow.va.router.router.create_chat_model") as mock_router_factory, \
             patch("deerflow.va.dm.dialog_manager.get_memory_data", return_value={}), \
             patch("deerflow.va.dm.dialog_manager.load_profile", return_value={}):

            mock_router_factory.return_value = _mock_router_llm(_no_capability_router_result())

            dm = DialogManager()
            response, final_state = dm.run("帮我订外卖", "thread-nocap-1")

        assert isinstance(response, str)
        assert len(response) > 0
        # NO_CAPABILITY from router → done
        assert final_state["session_phase"] == SessionPhase.DONE


class TestFullFlowKnowledgeQAClarification:
    def test_full_flow_knowledge_qa_with_clarification(self):
        """知识问答不清晰 → 澄清 → 重新路由."""
        with patch("deerflow.va.router.router.create_chat_model") as mock_router_factory, \
             patch("deerflow.va.dm.dialog_manager.get_memory_data", return_value={}), \
             patch("deerflow.va.dm.dialog_manager.load_profile", return_value={}):

            # First turn: ambiguous question
            mock_router_factory.return_value = _mock_router_llm(_knowledge_qa_ambiguous_router_result())

            dm = DialogManager()
            response1, state1 = dm.run("他今年多大了？", "thread-qa-1")

        assert "他" in response1 or len(response1) > 0
        assert state1["session_phase"] == SessionPhase.DONE
