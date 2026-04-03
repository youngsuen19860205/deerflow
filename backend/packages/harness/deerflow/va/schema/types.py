"""VA Schema type definitions: SlotDefinition, WorkflowStep, VATaskSchema."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SlotDefinition:
    """Definition of a slot (parameter) required by a VA task."""

    name: str
    description: str
    required: bool
    slot_type: str  # str|int|float|bool|enum|phone|url|datetime
    enum_values: list[str] = field(default_factory=list)
    default: Any = None
    source_hint: str = ""  # e.g. "user_profile.city"
    ask_question: str = ""


@dataclass
class WorkflowStep:
    """A single step in the workflow of a VA task."""

    step: int
    action: str
    params_template: dict[str, Any]
    expected_output: str
    on_error: str = "abort"  # abort|retry|skip|ask_user
    condition: str = ""  # empty = execute unconditionally


@dataclass
class VATaskSchema:
    """Complete schema definition for a VA task, including slots and workflow."""

    schema_id: str
    intent: str
    sub_intent: str
    name: str
    description: str
    capability_type: str  # skill|subagent|mcp|acp|tool|llm_direct
    capability_name: str
    slots: list[SlotDefinition] = field(default_factory=list)
    workflow: list[WorkflowStep] = field(default_factory=list)
    planner_hint: str = ""
    no_capability_message: str = ""
