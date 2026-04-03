"""VAPlanner: deterministic task planning with optional LLM fallback for complex intents."""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any

from deerflow.va.planner.capability_resolver import CapabilityResolver, build_runtime_context
from deerflow.va.planner.prompt import PLANNER_PROMPT_TEMPLATE
from deerflow.va.schema.registry import get_planner_schema_detail, lookup_schema
from deerflow.va.schema.types import SlotDefinition, VATaskSchema

logger = logging.getLogger(__name__)

_PLACEHOLDER_RE = re.compile(r"\{\{(\w+)\}\}")


class VAPlanner:
    """Plan VA tasks deterministically from the router result and matched schema.

    The primary path (``plan``) does not call the LLM; it validates/fills slots
    and instantiates the workflow from the registered schema.

    The secondary path (``plan_with_llm``) is used for COMPLEX intents where
    LLM reasoning is required to compose a multi-step task list.
    """

    def __init__(self) -> None:
        self._resolver = CapabilityResolver()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def plan(self, state: dict[str, Any]) -> dict[str, Any]:
        """Deterministic planning path (no LLM call).

        Reads from state:
            - state["router_result"]  – Router output dict
            - state.get("user_profile", {}) – user profile
            - state.get("messages", []) – conversation messages

        Returns a dict to merge into state:
            - task_list, slot_filling_state, session_phase
        """
        router_result = state.get("router_result") or {}
        intent = router_result.get("intent", "")
        sub_intent = router_result.get("sub_intent", "")
        router_slots: dict[str, Any] = router_result.get("slots") or {}
        user_profile: dict[str, Any] = state.get("user_profile") or {}
        messages = state.get("messages") or []
        turn_id = state.get("turn_id", "")
        task_id = state.get("task_id", "")

        # Build context text for slot inference
        context_text = self._messages_to_context(messages)

        schema = lookup_schema(intent, sub_intent)
        if schema is None:
            return self._no_capability_result(
                turn_id, task_id, f"没有找到意图 {intent}/{sub_intent} 对应的任务 Schema"
            )

        # Validate / fill slots
        slot_validation = self._validate_and_fill_slots(
            schema, router_slots, user_profile, context_text
        )

        if slot_validation["status"] == "SLOT_FILLING":
            return self._slot_filling_result(slot_validation, schema, task_id, turn_id)

        resolved_slots = slot_validation["resolved_slots"]

        # Check capability availability
        rt_ctx = build_runtime_context()
        resolve_result = self._resolver.resolve(schema, rt_ctx)

        # Build task list
        workflow = self._instantiate_workflow(schema, resolved_slots)
        cap_type = resolve_result.capability_type
        cap_name = resolve_result.capability_name
        plan_status = "READY" if resolve_result.available else "NO_CAPABILITY"

        task_item: dict[str, Any] = {
            "task_item_id": str(uuid.uuid4())[:8],
            "description": schema.description,
            "status": plan_status,
            "capability_type": cap_type,
            "capability_name": cap_name,
            "resolved_slots": resolved_slots,
            "workflow": workflow,
            "execution_mode": "sequential",
        }

        no_cap_msg = "" if resolve_result.available else (
            resolve_result.error_message or schema.no_capability_message or f"暂不支持 {schema.name}"
        )

        return {
            "task_list": [task_item],
            "slot_filling_state": None,
            "session_phase": "executing" if plan_status == "READY" else "done",
            "plan_result": {
                "task_id": task_id,
                "turn_id": turn_id,
                "plan_status": plan_status,
                "no_capability_message": no_cap_msg,
                "task_list": [task_item],
            },
        }

    def plan_with_llm(self, state: dict[str, Any], config: dict | None = None) -> dict[str, Any]:
        """LLM-assisted planning path for COMPLEX intents or when schema is insufficient.

        Calls the LLM with PLANNER_PROMPT_TEMPLATE to produce a structured task list.

        Args:
            state: Current VA state dict.
            config: Optional config dict (reserved for future use, e.g. model overrides).
        """
        from deerflow.models import create_chat_model

        router_result = state.get("router_result") or {}
        intent = router_result.get("intent", "")
        sub_intent = router_result.get("sub_intent", "")
        user_profile: dict[str, Any] = state.get("user_profile") or {}
        memory = state.get("memory_snapshot") or {}
        messages = state.get("messages") or []
        turn_id = state.get("turn_id", "")
        task_id = state.get("task_id", "")
        context_text = self._messages_to_context(messages)

        matched_schema = get_planner_schema_detail(intent, sub_intent) or "(无匹配 Schema)"

        prompt = PLANNER_PROMPT_TEMPLATE.format(
            name="DeerFlow VA",
            description="个人语音助手",
            router_result=json.dumps(router_result, ensure_ascii=False, indent=2),
            context=context_text,
            memory=json.dumps(memory, ensure_ascii=False, indent=2) if memory else "(无记忆)",
            user_profile=json.dumps(user_profile, ensure_ascii=False, indent=2) if user_profile else "(无用户画像)",
            matched_schema=matched_schema,
            turn_id=turn_id,
            task_id=task_id,
        )

        plan_result: dict[str, Any] = {
            "task_id": task_id,
            "turn_id": turn_id,
            "plan_status": "NO_CAPABILITY",
            "slot_filling_question": "",
            "missing_slot_name": "",
            "no_capability_message": "LLM 规划失败",
            "task_list": [],
        }

        try:
            model = create_chat_model(thinking_enabled=False)
            response = model.invoke(prompt)
            raw_text = getattr(response, "content", str(response))
            if isinstance(raw_text, list):
                raw_text = " ".join(
                    c.get("text", "") if isinstance(c, dict) else str(c) for c in raw_text
                )
            json_str = self._extract_json(raw_text)
            parsed = json.loads(json_str)
            plan_result.update(parsed)
        except Exception:
            logger.exception("VAPlanner.plan_with_llm: failed to parse LLM response")

        return {
            "task_list": plan_result.get("task_list", []),
            "plan_result": plan_result,
            "session_phase": "executing" if plan_result.get("plan_status") == "READY" else "done",
            "slot_filling_state": self._build_slot_filling_state(plan_result) if plan_result.get("plan_status") == "SLOT_FILLING" else None,
        }

    # ------------------------------------------------------------------
    # Slot validation helpers
    # ------------------------------------------------------------------

    def _validate_and_fill_slots(
        self,
        schema: VATaskSchema,
        router_slots: dict[str, Any],
        user_profile: dict[str, Any],
        context: str,
    ) -> dict[str, Any]:
        """Validate all schema slots and attempt to fill them.

        Returns a dict:
            {status: "READY"|"SLOT_FILLING", resolved_slots: {}, pending_slots: [], question: ""}
        """
        resolved: dict[str, Any] = {}
        pending: list[str] = []
        question = ""

        for slot in schema.slots:
            value = self._resolve_slot_value(slot, router_slots, user_profile)
            if value is not None:
                resolved[slot.name] = value
            elif slot.required:
                pending.append(slot.name)
                if not question:
                    question = slot.ask_question or f"请提供 {slot.name} 的值"
            else:
                if slot.default is not None:
                    resolved[slot.name] = slot.default

        if pending:
            return {
                "status": "SLOT_FILLING",
                "resolved_slots": resolved,
                "pending_slots": pending,
                "question": question,
            }

        return {
            "status": "READY",
            "resolved_slots": resolved,
            "pending_slots": [],
            "question": "",
        }

    def _resolve_slot_value(
        self,
        slot: SlotDefinition,
        router_slots: dict[str, Any],
        user_profile: dict[str, Any],
    ) -> Any:
        """Resolve a slot value using priority: router_slots → user_profile → None."""
        # 1. From router result
        if slot.name in router_slots and router_slots[slot.name] is not None:
            return router_slots[slot.name]

        # 2. From user profile via source_hint
        if slot.source_hint:
            value = self._read_from_profile(slot.source_hint, slot.name, user_profile, router_slots)
            if value is not None:
                return value

        return None

    def _read_from_profile(
        self,
        source_hint: str,
        slot_name: str,
        user_profile: dict[str, Any],
        router_slots: dict[str, Any],
    ) -> Any:
        """Parse source_hint and read from user_profile.

        Supported formats:
            "user_profile.field"
            "user_profile.field[key_slot]"
        """
        if not source_hint.startswith("user_profile."):
            return None

        path = source_hint[len("user_profile."):]

        # Handle indexed access: field[key_slot]
        bracket = path.find("[")
        if bracket != -1:
            field_name = path[:bracket]
            key_slot_name = path[bracket + 1:path.find("]")]
            key_value = router_slots.get(key_slot_name)
            if key_value is None:
                return None
            container = user_profile.get(field_name, {})
            if isinstance(container, dict):
                return container.get(key_value)
            return None

        # Simple field access: field or nested.field
        parts = path.split(".")
        obj: Any = user_profile
        for part in parts:
            if not isinstance(obj, dict):
                return None
            obj = obj.get(part)
        return obj

    # ------------------------------------------------------------------
    # Workflow helpers
    # ------------------------------------------------------------------

    def _instantiate_workflow(
        self, schema: VATaskSchema, resolved_slots: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """Instantiate the schema workflow by replacing {{slot_name}} placeholders."""
        steps: list[dict[str, Any]] = []
        for step in schema.workflow:
            # Evaluate condition
            if step.condition and not self._eval_condition(step.condition, resolved_slots):
                continue

            params = self._replace_placeholders(step.params_template, resolved_slots)
            steps.append({
                "step": step.step,
                "action": step.action,
                "params": params,
                "expected_output": step.expected_output,
                "on_error": step.on_error,
            })
        return steps

    def _replace_placeholders(self, obj: Any, slots: dict[str, Any]) -> Any:
        """Recursively replace {{slot_name}} in strings/dicts/lists."""
        if isinstance(obj, str):
            def replacer(m: re.Match) -> str:
                key = m.group(1)
                val = slots.get(key)
                return str(val) if val is not None else m.group(0)
            return _PLACEHOLDER_RE.sub(replacer, obj)
        if isinstance(obj, dict):
            return {k: self._replace_placeholders(v, slots) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self._replace_placeholders(item, slots) for item in obj]
        return obj

    def _eval_condition(self, condition: str, resolved_slots: dict[str, Any]) -> bool:
        """Evaluate a simple condition string against resolved_slots.

        Supports:
            "slot_name != null"
            "slot_name == true" / "== false"
            "slot_name == value"
        Returns True when the condition holds (step should execute).
        """
        if not condition:
            return True

        condition = condition.strip()

        # Pattern: slot_name != null / == null
        m = re.match(r"^(\w+)\s*(!=|==)\s*null$", condition, re.IGNORECASE)
        if m:
            slot_val = resolved_slots.get(m.group(1))
            if m.group(2) == "!=":
                return slot_val is not None
            return slot_val is None

        # Pattern: slot_name == true / false
        m = re.match(r"^(\w+)\s*==\s*(true|false)$", condition, re.IGNORECASE)
        if m:
            slot_val = resolved_slots.get(m.group(1))
            expected = m.group(2).lower() == "true"
            if isinstance(slot_val, bool):
                return slot_val == expected
            if isinstance(slot_val, str):
                return slot_val.lower() == str(expected).lower()
            return False

        # Pattern: slot_name == some_value
        m = re.match(r"^(\w+)\s*==\s*(.+)$", condition)
        if m:
            slot_val = resolved_slots.get(m.group(1))
            return str(slot_val) == m.group(2).strip()

        # Default: cannot evaluate → execute the step
        logger.debug("VAPlanner: cannot evaluate condition '%s', defaulting to True", condition)
        return True

    # ------------------------------------------------------------------
    # Result builders
    # ------------------------------------------------------------------

    def _no_capability_result(
        self, turn_id: str, task_id: str, message: str
    ) -> dict[str, Any]:
        plan_result = {
            "task_id": task_id,
            "turn_id": turn_id,
            "plan_status": "NO_CAPABILITY",
            "no_capability_message": message,
            "task_list": [],
        }
        return {
            "task_list": [],
            "slot_filling_state": None,
            "session_phase": "done",
            "plan_result": plan_result,
        }

    def _slot_filling_result(
        self,
        slot_validation: dict[str, Any],
        schema: VATaskSchema,
        task_id: str,
        turn_id: str,
    ) -> dict[str, Any]:
        pending_slots: list[str] = slot_validation.get("pending_slots", [])
        question: str = slot_validation.get("question", "")
        missing_slot_name = pending_slots[0] if pending_slots else ""
        plan_result = {
            "task_id": task_id,
            "turn_id": turn_id,
            "plan_status": "SLOT_FILLING",
            "slot_filling_question": question,
            "missing_slot_name": missing_slot_name,
            "task_list": [],
        }
        slot_filling_state = {
            "question": question,
            "pending_slots": pending_slots,
            "collected_slots": slot_validation.get("resolved_slots", {}),
            "retry_count": 0,
            "schema_id": schema.schema_id,
            "source_task_item_id": "",
        }
        return {
            "task_list": [],
            "slot_filling_state": slot_filling_state,
            "session_phase": "slot_filling",
            "plan_result": plan_result,
        }

    def _build_slot_filling_state(self, plan_result: dict[str, Any]) -> dict[str, Any]:
        return {
            "question": plan_result.get("slot_filling_question", ""),
            "pending_slots": [plan_result.get("missing_slot_name", "")] if plan_result.get("missing_slot_name") else [],
            "collected_slots": {},
            "retry_count": 0,
            "schema_id": "",
            "source_task_item_id": "",
        }

    @staticmethod
    def _extract_json(text: str) -> str:
        """Strip markdown code fences and return the raw JSON string."""
        text = text.strip()
        match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
        if match:
            return match.group(1).strip()
        return text

    @staticmethod
    def _messages_to_context(messages: list) -> str:
        if not messages:
            return "(无上下文)"
        lines: list[str] = []
        for msg in messages[-6:]:
            role = getattr(msg, "type", "unknown")
            content = getattr(msg, "content", str(msg))
            if isinstance(content, list):
                content = " ".join(
                    c.get("text", "") if isinstance(c, dict) else str(c) for c in content
                )
            lines.append(f"[{role}] {content}")
        return "\n".join(lines)
