"""Tests for the DialogManager class."""

import pytest
from unittest.mock import MagicMock, patch

from deerflow.va.dm.dialog_manager import DialogManager
from deerflow.va.dm.state import SessionPhase


def _empty_state(thread_id="thread-1"):
    return {
        "thread_id": thread_id,
        "turn_id": "",
        "task_id": "",
        "turn_count": 0,
        "session_phase": SessionPhase.IDLE,
        "last_intent": None,
        "intent_locked": False,
        "router_result": None,
        "task_list": None,
        "slot_filling_state": None,
        "memory_snapshot": None,
        "user_profile": None,
        "messages": [],
        "artifacts": None,
        "todos": None,
    }


class TestDecideRouting:
    def test_decide_routing_new_query(self):
        """Idle state: run Router and Planner."""
        dm = DialogManager()
        state = _empty_state()
        state["session_phase"] = SessionPhase.IDLE
        state["intent_locked"] = False

        decision = dm.decide_routing(state)
        assert decision["run_router"] is True
        assert decision["run_planner"] is True

    def test_decide_routing_slot_filling(self):
        """Slot-filling + intent_locked: skip Router, run Planner."""
        dm = DialogManager()
        state = _empty_state()
        state["session_phase"] = SessionPhase.SLOT_FILLING
        state["intent_locked"] = True

        decision = dm.decide_routing(state)
        assert decision["run_router"] is False
        assert decision["run_planner"] is True

    def test_decide_routing_clarifying(self):
        """Clarifying + intent_unlocked: run Router and Planner."""
        dm = DialogManager()
        state = _empty_state()
        state["session_phase"] = SessionPhase.CLARIFYING
        state["intent_locked"] = False

        decision = dm.decide_routing(state)
        assert decision["run_router"] is True
        assert decision["run_planner"] is True

    def test_decide_routing_executing(self):
        """Executing: skip Router and Planner."""
        dm = DialogManager()
        state = _empty_state()
        state["session_phase"] = SessionPhase.EXECUTING

        decision = dm.decide_routing(state)
        assert decision["run_router"] is False
        assert decision["run_planner"] is False


class TestNewTurn:
    def test_new_turn_increments_count(self):
        dm = DialogManager()
        state = _empty_state()

        with patch("deerflow.va.dm.dialog_manager.get_memory_data", return_value={}), \
             patch("deerflow.va.dm.dialog_manager.load_profile", return_value={}):
            update = dm.new_turn("thread-1", state)

        assert update["turn_count"] == 1
        assert update["turn_id"].startswith("thread-1-t1-")
        assert update["task_id"].startswith("task-")

    def test_new_turn_increments_twice(self):
        dm = DialogManager()
        state = _empty_state()
        state["turn_count"] = 5

        with patch("deerflow.va.dm.dialog_manager.get_memory_data", return_value={}), \
             patch("deerflow.va.dm.dialog_manager.load_profile", return_value={}):
            update = dm.new_turn("thread-2", state)

        assert update["turn_count"] == 6

    def test_new_turn_handles_memory_error_gracefully(self):
        dm = DialogManager()
        state = _empty_state()

        # Simulate memory failure
        with patch("deerflow.va.dm.dialog_manager.get_memory_data", side_effect=RuntimeError("DB down")), \
             patch("deerflow.va.dm.dialog_manager.load_profile", return_value={}):
            update = dm.new_turn("thread-1", state)

        assert update["memory_snapshot"] == {}


class TestProcessSlotFillingReply:
    def test_process_slot_filling_all_filled(self):
        """After filling the last pending slot, session_phase transitions to planning."""
        dm = DialogManager()
        state = _empty_state()
        state["session_phase"] = SessionPhase.SLOT_FILLING
        state["intent_locked"] = True
        state["router_result"] = {"intent": "QUICK_CMD", "sub_intent": "CALL", "slots": {}}
        state["slot_filling_state"] = {
            "question": "请问您要打给谁？",
            "pending_slots": ["contact_name"],
            "collected_slots": {},
            "retry_count": 0,
            "schema_id": "quick_cmd.call",
            "source_task_item_id": "",
        }

        update = dm.process_slot_filling_reply("妈妈", state)
        assert update["session_phase"] == SessionPhase.PLANNING
        assert "contact_name" in update["router_result"]["slots"]

    def test_process_slot_filling_retry_limit(self):
        """After retry_count >= 3, reset intent and return to IDLE."""
        dm = DialogManager()
        state = _empty_state()
        state["session_phase"] = SessionPhase.SLOT_FILLING
        state["slot_filling_state"] = {
            "question": "?",
            "pending_slots": ["contact_name"],
            "collected_slots": {},
            "retry_count": 3,  # already at limit
            "schema_id": "quick_cmd.call",
            "source_task_item_id": "",
        }

        update = dm.process_slot_filling_reply("", state)
        assert update["session_phase"] == SessionPhase.IDLE
        assert update["intent_locked"] is False
        assert update["slot_filling_state"] is None


class TestFinalizeTurn:
    def test_finalize_turn_sets_done(self):
        dm = DialogManager()
        state = _empty_state()
        state["last_intent"] = "QUICK_CMD"
        state["session_phase"] = SessionPhase.EXECUTING

        update = dm.finalize_turn(state)
        assert update["session_phase"] == SessionPhase.DONE
        assert update["last_intent"] == "QUICK_CMD"
