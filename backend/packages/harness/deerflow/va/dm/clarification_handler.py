"""ClarificationHandler: generates clarification questions and classifies user replies."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ClarificationType(str, Enum):
    """Type of clarification interaction."""

    SLOT_FILLING = "slot_filling"
    INTENT_CLARIFY = "intent_clarify"
    EXEC_CLARIFY = "exec_clarify"


@dataclass
class ClarificationResult:
    """Result of a clarification generation call."""

    type: ClarificationType
    question: str
    clarification_subtype: str = ""
    options: list[str] = field(default_factory=list)
    schema_id: str = ""
    pending_slot: str = ""


class ClarificationHandler:
    """Generate clarification questions and classify user replies during a VA session."""

    def make_slot_question(
        self,
        schema_id: str,
        missing_slot_name: str,
        router_result: dict[str, Any],
        user_profile: dict[str, Any] | None = None,
    ) -> ClarificationResult:
        """Generate a slot-filling clarification question without calling the LLM.

        The question text is sourced directly from the schema's ask_question field.

        Args:
            schema_id: The schema ID used to look up the slot definition.
            missing_slot_name: The slot that needs to be filled.
            router_result: Current router output (for context/personalisation).
            user_profile: Optional user profile for personalised wording.

        Returns:
            A ClarificationResult with ClarificationType.SLOT_FILLING.
        """
        from deerflow.va.schema.registry import VA_SCHEMA_REGISTRY

        question = f"请提供 {missing_slot_name} 的值"
        options: list[str] = []

        # Look up the schema to get the ask_question and enum_values
        for schema in VA_SCHEMA_REGISTRY.values():
            if schema.schema_id == schema_id:
                for slot in schema.slots:
                    if slot.name == missing_slot_name:
                        if slot.ask_question:
                            question = slot.ask_question
                        if slot.enum_values:
                            options = slot.enum_values
                        break
                break

        return ClarificationResult(
            type=ClarificationType.SLOT_FILLING,
            question=question,
            options=options,
            schema_id=schema_id,
            pending_slot=missing_slot_name,
        )

    def make_intent_clarification(
        self, router_result: dict[str, Any]
    ) -> ClarificationResult:
        """Generate an intent clarification question from the router result.

        Args:
            router_result: Current router output containing clarification_question
                           and ambiguity_type.

        Returns:
            A ClarificationResult with ClarificationType.INTENT_CLARIFY.
        """
        question = router_result.get("clarification_question", "请问您是想做什么？")
        ambiguity_type = router_result.get("ambiguity_type", "")

        return ClarificationResult(
            type=ClarificationType.INTENT_CLARIFY,
            question=question,
            clarification_subtype=ambiguity_type,
        )

    def classify_user_reply(
        self,
        user_reply: str,
        current_phase: str,
        slot_filling_state: dict[str, Any] | None,
    ) -> dict[str, str]:
        """Classify a user reply to determine what action to take next.

        Args:
            user_reply: The user's text reply.
            current_phase: The current session phase (e.g. "slot_filling").
            slot_filling_state: The current slot-filling state dict.

        Returns:
            A dict with keys:
                - action: "fill_slot" | "re_route" | "continue_exec"
                - reason: human-readable explanation
        """
        reply_lower = user_reply.strip().lower()

        # Slot-filling phase: treat reply as slot value
        if current_phase == "slot_filling" and slot_filling_state:
            pending = slot_filling_state.get("pending_slots", [])
            if pending:
                return {
                    "action": "fill_slot",
                    "reason": f"用户提供了槽位 '{pending[0]}' 的值",
                }

        # Clarifying phase or ambiguous reply → re-route
        if current_phase == "clarifying":
            return {
                "action": "re_route",
                "reason": "处于澄清阶段，对用户回复重新进行路由",
            }

        # Explicit "cancel" or "quit" keywords
        if any(kw in reply_lower for kw in ("取消", "算了", "不了", "退出")):
            return {
                "action": "re_route",
                "reason": "用户取消了当前操作",
            }

        # Default: continue execution
        return {
            "action": "continue_exec",
            "reason": "用户回复已收到，继续执行",
        }
