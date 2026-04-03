"""VA thread state definitions: VAThreadState TypedDict and SessionPhase enum."""

from __future__ import annotations

from enum import Enum
from typing import NotRequired, TypedDict


class SessionPhase(str, Enum):
    """Phase of the current VA dialog session."""

    IDLE = "idle"
    ROUTING = "routing"
    PLANNING = "planning"
    SLOT_FILLING = "slot_filling"
    CLARIFYING = "clarifying"
    EXECUTING = "executing"
    DONE = "done"


class VAThreadState(TypedDict):
    """Full state dict for a single VA dialog session / thread."""

    # Identity
    thread_id: str
    turn_id: str
    task_id: str
    turn_count: int

    # Phase control
    session_phase: str
    last_intent: NotRequired[str | None]
    intent_locked: bool

    # Router output
    router_result: NotRequired[dict | None]

    # Planner state
    task_list: NotRequired[list | None]
    slot_filling_state: NotRequired[dict | None]

    # Memory snapshot (per-turn)
    memory_snapshot: NotRequired[dict | None]
    user_profile: NotRequired[dict | None]

    # Execution results (mirrors fields from ThreadState)
    messages: list
    artifacts: NotRequired[list | None]
    todos: NotRequired[list | None]
