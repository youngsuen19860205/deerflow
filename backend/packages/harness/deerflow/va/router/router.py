"""VARouter: intent classification and slot extraction for the Voice Assistant."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Any

from deerflow.models import create_chat_model
from deerflow.va.router.prompt import ROUTER_PROMPT_TEMPLATE
from deerflow.va.schema.registry import get_router_capability_summary

logger = logging.getLogger(__name__)

_DEFAULT_ROUTER_RESULT: dict[str, Any] = {
    "intent": "CHITCHAT",
    "sub_intent": "",
    "sub_intents": [],
    "confidence": 0.0,
    "slots": {},
    "missing_slots": [],
    "clarification_needed": False,
    "clarification_question": "",
    "ambiguity_type": "",
    "no_capability_reason": "",
}


def _extract_json(text: str) -> str:
    """Strip markdown code fences and return the raw JSON string."""
    # Remove ```json ... ``` or ``` ... ``` wrappers
    text = text.strip()
    match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if match:
        return match.group(1).strip()
    return text


def _build_context_snippet(messages: list) -> str:
    """Build a short context snippet from the last 6 messages (up to 3 rounds)."""
    if not messages:
        return "(无上下文)"
    recent = messages[-6:]
    lines: list[str] = []
    for msg in recent:
        role = getattr(msg, "type", "unknown")
        content = getattr(msg, "content", str(msg))
        if isinstance(content, list):
            content = " ".join(c.get("text", "") if isinstance(c, dict) else str(c) for c in content)
        lines.append(f"[{role}] {content}")
    return "\n".join(lines)


class VARouter:
    """Route user queries to the correct intent and extract slot values."""

    def route(self, state: dict[str, Any]) -> dict[str, Any]:
        """Classify the user intent and extract slots from the current state.

        Reads from state:
            - state["messages"][-1].content  – current user query
            - state.get("memory_snapshot", {}) – memory context
            - state.get("user_profile", {}) – user profile
            - state.get("messages", [])[-6:] – recent context

        Returns a dict with keys to merge into state:
            - router_result: dict
            - intent_locked: bool
            - session_phase: str
            - last_intent: str
        """
        messages = state.get("messages", [])
        query = ""
        if messages:
            last_msg = messages[-1]
            query = getattr(last_msg, "content", "") or ""
            if isinstance(query, list):
                query = " ".join(
                    c.get("text", "") if isinstance(c, dict) else str(c) for c in query
                )

        memory = state.get("memory_snapshot", {})
        user_profile = state.get("user_profile", {})
        context = _build_context_snippet(messages)
        capability_summary = get_router_capability_summary()

        prompt = ROUTER_PROMPT_TEMPLATE.format(
            name="DeerFlow VA",
            description="个人语音助手",
            query=query,
            context=context,
            memory=json.dumps(memory, ensure_ascii=False, indent=2) if memory else "(无记忆)",
            user_profile=json.dumps(user_profile, ensure_ascii=False, indent=2) if user_profile else "(无用户画像)",
            capability_summary=capability_summary,
            current_datetime=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )

        router_result = dict(_DEFAULT_ROUTER_RESULT)
        try:
            model = create_chat_model(thinking_enabled=False)
            response = model.invoke(prompt)
            raw_text = getattr(response, "content", str(response))
            if isinstance(raw_text, list):
                raw_text = " ".join(
                    c.get("text", "") if isinstance(c, dict) else str(c) for c in raw_text
                )
            json_str = _extract_json(raw_text)
            parsed = json.loads(json_str)
            router_result.update(parsed)
        except Exception:
            logger.exception("VARouter: failed to parse LLM response; using default CHITCHAT")

        intent = router_result.get("intent", "CHITCHAT")
        clarification_needed = bool(router_result.get("clarification_needed", False))

        if clarification_needed:
            session_phase = "clarifying"
            intent_locked = False
        elif intent == "NO_CAPABILITY":
            session_phase = "done"
            intent_locked = False
        else:
            session_phase = "planning"
            intent_locked = True

        return {
            "router_result": router_result,
            "intent_locked": intent_locked,
            "session_phase": session_phase,
            "last_intent": intent,
        }
