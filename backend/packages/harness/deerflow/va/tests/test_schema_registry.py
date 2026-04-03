"""Tests for the VA schema registry."""

import pytest

from deerflow.va.schema.registry import (
    VA_SCHEMA_REGISTRY,
    get_planner_schema_detail,
    get_router_capability_summary,
    lookup_schema,
)


class TestLookupSchema:
    def test_lookup_schema_call(self):
        schema = lookup_schema("QUICK_CMD", "CALL")
        assert schema is not None
        assert schema.schema_id == "quick_cmd.call"
        assert schema.intent == "QUICK_CMD"
        assert schema.sub_intent == "CALL"
        assert schema.name == "打电话"

    def test_lookup_schema_weather(self):
        schema = lookup_schema("QUICK_CMD", "WEATHER")
        assert schema is not None
        assert schema.schema_id == "quick_cmd.weather"

    def test_lookup_schema_chitchat(self):
        schema = lookup_schema("CHITCHAT", "")
        assert schema is not None
        assert schema.schema_id == "chitchat"

    def test_lookup_schema_knowledge_qa(self):
        schema = lookup_schema("KNOWLEDGE_QA", "")
        assert schema is not None
        assert schema.schema_id == "knowledge.qa"

    def test_lookup_schema_unknown(self):
        schema = lookup_schema("UNKNOWN_INTENT", "UNKNOWN_SUB")
        assert schema is None

    def test_lookup_schema_wrong_sub_intent(self):
        schema = lookup_schema("QUICK_CMD", "NONEXISTENT")
        assert schema is None

    def test_registry_has_nine_entries(self):
        assert len(VA_SCHEMA_REGISTRY) == 9


class TestRouterCapabilitySummary:
    def test_router_capability_summary_contains_all_intents(self):
        summary = get_router_capability_summary()
        assert "QUICK_CMD" in summary
        assert "SEARCH" in summary
        assert "KNOWLEDGE_QA" in summary
        assert "CHITCHAT" in summary

    def test_router_capability_summary_contains_sub_intents(self):
        summary = get_router_capability_summary()
        assert "CALL" in summary
        assert "WEATHER" in summary
        assert "PC_SETTING" in summary
        assert "OPEN_URL" in summary
        assert "IMAGE_SEARCH" in summary
        assert "TEXT_SEARCH" in summary
        assert "WEB_SEARCH" in summary

    def test_router_capability_summary_is_string(self):
        summary = get_router_capability_summary()
        assert isinstance(summary, str)
        assert len(summary) > 0


class TestAllRequiredSlotsHaveAskQuestion:
    def test_all_required_slots_have_ask_question(self):
        """Every required slot must have a non-empty ask_question."""
        for key, schema in VA_SCHEMA_REGISTRY.items():
            for slot in schema.slots:
                if slot.required:
                    assert slot.ask_question, (
                        f"Schema {key}, slot '{slot.name}' is required but has no ask_question"
                    )


class TestAllWorkflowsHaveAtLeastOneStep:
    def test_all_workflows_have_at_least_one_step(self):
        """Every schema must have at least one workflow step."""
        for key, schema in VA_SCHEMA_REGISTRY.items():
            assert len(schema.workflow) >= 1, (
                f"Schema {key} has no workflow steps"
            )


class TestGetPlannerSchemaDetail:
    def test_planner_detail_contains_slots(self):
        detail = get_planner_schema_detail("QUICK_CMD", "CALL")
        assert "contact_name" in detail
        assert "phone_number" in detail

    def test_planner_detail_unknown_returns_empty(self):
        detail = get_planner_schema_detail("NONEXISTENT", "")
        assert detail == ""

    def test_planner_detail_contains_workflow(self):
        detail = get_planner_schema_detail("QUICK_CMD", "WEATHER")
        assert "web_search" in detail
        assert "Workflow" in detail
