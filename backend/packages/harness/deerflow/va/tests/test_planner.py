"""Tests for the VAPlanner class."""

import pytest

from deerflow.va.planner.planner import VAPlanner
from deerflow.va.schema.registry import lookup_schema


def _router_result(intent, sub_intent, slots=None):
    return {
        "intent": intent,
        "sub_intent": sub_intent,
        "sub_intents": [],
        "confidence": 0.9,
        "slots": slots or {},
        "missing_slots": [],
        "clarification_needed": False,
        "clarification_question": "",
    }


def _make_state(router_result, user_profile=None, messages=None):
    return {
        "router_result": router_result,
        "user_profile": user_profile or {},
        "messages": messages or [],
        "turn_id": "t1",
        "task_id": "task-1",
    }


class TestVAPlanner:
    def test_plan_weather_all_slots_ready(self):
        """All required slots present → plan_status=READY and workflow instantiated."""
        router_result = _router_result(
            "QUICK_CMD", "WEATHER", slots={"location": "上海", "date": "today"}
        )
        state = _make_state(router_result)
        planner = VAPlanner()
        result = planner.plan(state)

        plan = result["plan_result"]
        assert plan["plan_status"] == "READY"
        task_list = result["task_list"]
        assert len(task_list) == 1
        workflow = task_list[0]["workflow"]
        assert len(workflow) >= 1
        # Verify placeholder replacement
        first_step_params = workflow[0]["params"]
        assert "上海" in str(first_step_params)

    def test_plan_call_missing_contact(self):
        """Required slot 'contact_name' missing → plan_status=SLOT_FILLING."""
        router_result = _router_result("QUICK_CMD", "CALL", slots={})
        state = _make_state(router_result)
        planner = VAPlanner()
        result = planner.plan(state)

        plan = result["plan_result"]
        assert plan["plan_status"] == "SLOT_FILLING"
        assert plan["slot_filling_question"] != ""
        assert result["slot_filling_state"] is not None
        assert "contact_name" in result["slot_filling_state"]["pending_slots"]

    def test_plan_call_user_profile_auto_fill(self):
        """If contact_name is in user_profile.quick_contacts, phone auto-filled."""
        router_result = _router_result(
            "QUICK_CMD", "CALL", slots={"contact_name": "妈妈"}
        )
        user_profile = {"quick_contacts": {"妈妈": "13800138000"}}
        state = _make_state(router_result, user_profile=user_profile)
        planner = VAPlanner()
        result = planner.plan(state)

        plan = result["plan_result"]
        assert plan["plan_status"] == "READY"
        task = result["task_list"][0]
        assert task["resolved_slots"].get("phone_number") == "13800138000"

    def test_plan_chitchat(self):
        """CHITCHAT schema has no required slots → should be READY immediately."""
        router_result = _router_result("CHITCHAT", "")
        state = _make_state(router_result)
        planner = VAPlanner()
        result = planner.plan(state)

        plan = result["plan_result"]
        assert plan["plan_status"] == "READY"

    def test_plan_unknown_schema(self):
        """Unknown intent/sub_intent → NO_CAPABILITY."""
        router_result = _router_result("NONEXISTENT", "NOTHING")
        state = _make_state(router_result)
        planner = VAPlanner()
        result = planner.plan(state)

        plan = result["plan_result"]
        assert plan["plan_status"] == "NO_CAPABILITY"

    def test_instantiate_workflow_placeholder_replacement(self):
        """Verify that {{slot_name}} placeholders are replaced correctly."""
        schema = lookup_schema("QUICK_CMD", "WEATHER")
        assert schema is not None
        planner = VAPlanner()
        resolved_slots = {"location": "深圳", "date": "tomorrow", "weather_type": "all"}
        workflow = planner._instantiate_workflow(schema, resolved_slots)
        assert len(workflow) >= 1
        first_params = workflow[0]["params"]
        assert "深圳" in str(first_params)
        assert "tomorrow" in str(first_params)

    def test_condition_evaluation_not_null(self):
        """Condition 'slot != null' should be True when slot has a value."""
        planner = VAPlanner()
        assert planner._eval_condition("phone_number != null", {"phone_number": "123"}) is True
        assert planner._eval_condition("phone_number != null", {"phone_number": None}) is False
        assert planner._eval_condition("phone_number != null", {}) is False

    def test_condition_evaluation_equals_null(self):
        """Condition 'slot == null' should be True when slot is absent."""
        planner = VAPlanner()
        assert planner._eval_condition("phone_number == null", {}) is True
        assert planner._eval_condition("phone_number == null", {"phone_number": "123"}) is False

    def test_condition_evaluation_bool(self):
        """Condition 'slot == true' should evaluate correctly."""
        planner = VAPlanner()
        assert planner._eval_condition("fetch_content == true", {"fetch_content": True}) is True
        assert planner._eval_condition("fetch_content == true", {"fetch_content": False}) is False
        assert planner._eval_condition("fetch_content == false", {"fetch_content": False}) is True

    def test_condition_evaluation_empty_always_executes(self):
        """Empty condition means the step always executes."""
        planner = VAPlanner()
        assert planner._eval_condition("", {}) is True

    def test_conditional_step_skipped(self):
        """Workflow step with condition=False should be skipped."""
        schema = lookup_schema("QUICK_CMD", "CALL")
        assert schema is not None
        planner = VAPlanner()
        # phone_number is None → step2 condition 'phone_number != null' is False
        resolved_slots = {"contact_name": "妈妈", "phone_number": None, "call_type": "voice"}
        workflow = planner._instantiate_workflow(schema, resolved_slots)
        # Only step1 (lookup_contact) should be included; step2 skipped
        actions = [s["action"] for s in workflow]
        assert "lookup_contact" in actions
        assert "make_call" not in actions

    def test_conditional_step_included(self):
        """Workflow step with condition=True should be included."""
        schema = lookup_schema("QUICK_CMD", "CALL")
        assert schema is not None
        planner = VAPlanner()
        resolved_slots = {"contact_name": "妈妈", "phone_number": "13800138000", "call_type": "voice"}
        workflow = planner._instantiate_workflow(schema, resolved_slots)
        actions = [s["action"] for s in workflow]
        assert "lookup_contact" in actions
        assert "make_call" in actions
