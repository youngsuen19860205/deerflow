"""CapabilityResolver: three-step capability verification with graceful degradation."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from deerflow.va.schema.types import VATaskSchema

logger = logging.getLogger(__name__)


@dataclass
class ResolveResult:
    """Result of a capability resolution attempt."""

    available: bool
    capability_type: str
    capability_name: str
    degraded: bool = False
    degradation_reason: str = ""
    error_message: str = ""


def build_runtime_context() -> dict:
    """Build a runtime context dict summarising all registered capabilities.

    Returns:
        A dict with keys: tools, skills, subagents, acp_agents.
    """
    context: dict = {
        "tools": [],
        "skills": [],
        "subagents": [],
        "acp_agents": [],
    }

    # Tools
    try:
        from deerflow.tools.tools import get_available_tools

        context["tools"] = [t.name if hasattr(t, "name") else str(t) for t in get_available_tools()]
    except Exception:
        logger.debug("CapabilityResolver: could not load tools", exc_info=True)

    # Skills
    try:
        from deerflow.skills.loader import load_skills

        context["skills"] = [s.name for s in load_skills(enabled_only=True)]
    except Exception:
        logger.debug("CapabilityResolver: could not load skills", exc_info=True)

    # Subagents
    try:
        from deerflow.subagents.registry import get_available_subagent_names

        context["subagents"] = get_available_subagent_names()
    except Exception:
        logger.debug("CapabilityResolver: could not load subagents", exc_info=True)

    # ACP agents
    try:
        from deerflow.config.acp_config import get_acp_agents

        context["acp_agents"] = list(get_acp_agents().keys())
    except Exception:
        logger.debug("CapabilityResolver: could not load ACP agents", exc_info=True)

    return context


class CapabilityResolver:
    """Three-step capability verification with graceful degradation.

    Step 1 – Registration check: verify the capability is registered.
    Step 2 – Runtime availability: verify the capability is currently usable.
    Step 3 – Pass: return available=True.

    If any step fails, attempt degradation:
        skill  → tool → llm_direct
        subagent → llm_direct
        acp → subagent(general-purpose) → llm_direct
        tool → llm_direct
    """

    def resolve(self, schema: VATaskSchema, runtime_context: dict | None = None) -> ResolveResult:
        """Resolve capability availability for the given schema.

        Args:
            schema: The VATaskSchema to resolve.
            runtime_context: Optional pre-built runtime context dict. If None,
                             build_runtime_context() is called automatically.

        Returns:
            A ResolveResult indicating whether the capability is available and
            whether any degradation was applied.
        """
        if runtime_context is None:
            runtime_context = build_runtime_context()

        cap_type = schema.capability_type
        cap_name = schema.capability_name

        result = self._check(cap_type, cap_name, runtime_context)
        if result.available:
            return result

        # Degradation chain
        degradation_reason = f"原能力 {cap_type}/{cap_name} 不可用"
        fallback = self._try_degrade(cap_type, cap_name, runtime_context)
        if fallback is not None:
            return ResolveResult(
                available=True,
                capability_type=fallback[0],
                capability_name=fallback[1],
                degraded=True,
                degradation_reason=degradation_reason,
            )

        return ResolveResult(
            available=False,
            capability_type=cap_type,
            capability_name=cap_name,
            error_message=f"能力 {cap_type}/{cap_name} 不可用且无法降级",
        )

    def _check(self, cap_type: str, cap_name: str, ctx: dict) -> ResolveResult:
        """Step 1 + Step 2: registration and runtime availability check."""
        available = False

        if cap_type == "tool":
            available = cap_name in ctx.get("tools", [])
        elif cap_type == "skill":
            available = cap_name in ctx.get("skills", [])
        elif cap_type == "subagent":
            available = cap_name in ctx.get("subagents", [])
        elif cap_type == "acp":
            available = cap_name in ctx.get("acp_agents", [])
        elif cap_type in ("llm_direct", "mcp"):
            # llm_direct is always available; mcp availability is optimistically assumed
            available = True
        else:
            logger.warning("CapabilityResolver: unknown capability_type '%s'", cap_type)
            available = False

        return ResolveResult(available=available, capability_type=cap_type, capability_name=cap_name)

    def _try_degrade(
        self, cap_type: str, cap_name: str, ctx: dict
    ) -> tuple[str, str] | None:
        """Attempt degradation and return (new_type, new_name) or None."""
        if cap_type == "skill":
            # skill → tool (use first action name as tool name) → llm_direct
            if ctx.get("tools"):
                return ("tool", ctx["tools"][0])
            return ("llm_direct", "lead_agent")

        if cap_type == "subagent":
            return ("llm_direct", "lead_agent")

        if cap_type == "acp":
            if "general-purpose" in ctx.get("subagents", []):
                return ("subagent", "general-purpose")
            return ("llm_direct", "lead_agent")

        if cap_type == "tool":
            return ("llm_direct", "lead_agent")

        return None
