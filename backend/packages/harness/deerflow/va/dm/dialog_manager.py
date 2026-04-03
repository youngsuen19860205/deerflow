"""DialogManager: turn management and VA session orchestration."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from deerflow.va.dm.clarification_handler import ClarificationHandler
from deerflow.va.dm.state import SessionPhase
from deerflow.va.planner.planner import VAPlanner
from deerflow.va.router.router import VARouter
from deerflow.va.schema.registry import lookup_schema

# Module-level imports for memory and profile (wrapped so tests can mock them)
try:
    from deerflow.agents.memory.updater import get_memory_data
except ImportError:
    def get_memory_data(**_kwargs):  # type: ignore[misc]
        return {}

try:
    from deerflow.va.user_profile.updater import load_profile
except ImportError:
    def load_profile(**_kwargs):  # type: ignore[misc]
        return {}

logger = logging.getLogger(__name__)

_MAX_SLOT_RETRY = 3


class DialogManager:
    """Orchestrate a full VA dialog session.

    Responsibilities:
    - Turn ID / Task ID generation
    - Loading memory_snapshot and user_profile per turn
    - Routing decisions (run_router / run_planner)
    - Slot-filling management
    - Task execution dispatch
    - Memory and UserProfile post-turn updates
    """

    def __init__(self) -> None:
        self._router = VARouter()
        self._planner = VAPlanner()
        self._clarification_handler = ClarificationHandler()

    # ------------------------------------------------------------------
    # Turn lifecycle
    # ------------------------------------------------------------------

    def new_turn(self, thread_id: str, state: dict[str, Any]) -> dict[str, Any]:
        """Begin a new dialog turn: generate IDs and snapshot memory/profile.

        Args:
            thread_id: The unique identifier for this dialog thread.
            state: The current VA state dict.

        Returns:
            An update dict with new turn_id, task_id, turn_count, and snapshots.
        """
        turn_count = state.get("turn_count", 0) + 1
        turn_id = f"{thread_id}-t{turn_count}-{uuid.uuid4().hex[:6]}"
        task_id = f"task-{uuid.uuid4().hex[:8]}"

        # Snapshot memory
        memory_snapshot: dict[str, Any] = {}
        try:
            memory_snapshot = get_memory_data() or {}
        except Exception:
            logger.debug("DialogManager.new_turn: could not load memory snapshot", exc_info=True)

        # Load user profile
        user_profile: dict[str, Any] = {}
        try:
            user_profile = load_profile()
        except Exception:
            logger.debug("DialogManager.new_turn: could not load user profile", exc_info=True)

        return {
            "thread_id": thread_id,
            "turn_id": turn_id,
            "task_id": task_id,
            "turn_count": turn_count,
            "memory_snapshot": memory_snapshot,
            "user_profile": user_profile,
        }

    def decide_routing(self, state: dict[str, Any]) -> dict[str, str | bool]:
        """Decide whether to run the Router and/or Planner for this turn.

        Rules:
        1. phase=SLOT_FILLING & intent_locked=True  → run_router=no,  run_planner=yes
        2. phase=CLARIFYING  & intent_locked=False  → run_router=yes, run_planner=yes
        3. phase=EXECUTING                          → run_router=no,  run_planner=no
        4. other                                    → run_router=yes, run_planner=yes

        Returns:
            {"run_router": bool, "run_planner": bool, "reason": str}
        """
        phase = state.get("session_phase", SessionPhase.IDLE)
        intent_locked = state.get("intent_locked", False)

        if phase == SessionPhase.SLOT_FILLING and intent_locked:
            return {"run_router": False, "run_planner": True, "reason": "补槽阶段，跳过 Router 直接规划"}

        if phase == SessionPhase.CLARIFYING and not intent_locked:
            return {"run_router": True, "run_planner": True, "reason": "澄清阶段，重新路由并规划"}

        if phase == SessionPhase.EXECUTING:
            return {"run_router": False, "run_planner": False, "reason": "执行阶段，跳过路由和规划"}

        return {"run_router": True, "run_planner": True, "reason": "正常流程，执行路由和规划"}

    def finalize_turn(self, state: dict[str, Any]) -> dict[str, Any]:
        """Finalize the turn: update session_phase and last_intent.

        Args:
            state: Current VA state.

        Returns:
            Update dict with updated session_phase and last_intent.
        """
        last_intent = state.get("last_intent") or ""
        return {
            "session_phase": SessionPhase.DONE,
            "last_intent": last_intent,
        }

    def handle_no_capability(self, state: dict[str, Any]) -> dict[str, Any]:
        """Generate a user-facing 'no capability' response.

        Args:
            state: Current VA state.

        Returns:
            Update dict with response and updated session_phase.
        """
        router_result = state.get("router_result") or {}
        no_cap_reason = router_result.get("no_capability_reason", "")
        plan_result = state.get("plan_result") or {}
        no_cap_msg = plan_result.get("no_capability_message", "")

        message = no_cap_msg or no_cap_reason or "抱歉，我目前没有执行该操作的能力。"

        return {
            "response": message,
            "session_phase": SessionPhase.DONE,
        }

    # ------------------------------------------------------------------
    # Slot filling
    # ------------------------------------------------------------------

    def process_slot_filling_reply(
        self, user_reply: str, state: dict[str, Any]
    ) -> dict[str, Any]:
        """Process a user reply during slot-filling.

        Fills the first pending slot with the user's reply.  If all slots are
        filled, transitions to planning.  If retry limit is exceeded, resets intent.

        Args:
            user_reply: The raw user reply text.
            state: Current VA state.

        Returns:
            Updated state fragment.
        """
        slot_filling_state: dict[str, Any] = dict(state.get("slot_filling_state") or {})
        pending_slots: list[str] = list(slot_filling_state.get("pending_slots", []))
        collected_slots: dict[str, Any] = dict(slot_filling_state.get("collected_slots", {}))
        retry_count: int = slot_filling_state.get("retry_count", 0)
        schema_id: str = slot_filling_state.get("schema_id", "")

        if retry_count >= _MAX_SLOT_RETRY:
            logger.info("DialogManager: slot-filling retry limit reached; resetting intent")
            return {
                "slot_filling_state": None,
                "session_phase": SessionPhase.IDLE,
                "intent_locked": False,
                "router_result": None,
            }

        parsed_value = self._parse_slot_from_reply(user_reply)

        if pending_slots:
            current_slot = pending_slots[0]
            if parsed_value:
                collected_slots[current_slot] = parsed_value
                pending_slots = pending_slots[1:]
                retry_count = 0
            else:
                retry_count += 1

        slot_filling_state["collected_slots"] = collected_slots
        slot_filling_state["pending_slots"] = pending_slots
        slot_filling_state["retry_count"] = retry_count

        if not pending_slots:
            # All slots collected → merge into router_result and transition to planning
            router_result = dict(state.get("router_result") or {})
            existing_slots = dict(router_result.get("slots") or {})
            existing_slots.update(collected_slots)
            router_result["slots"] = existing_slots
            return {
                "slot_filling_state": slot_filling_state,
                "router_result": router_result,
                "session_phase": SessionPhase.PLANNING,
            }

        # Still pending → generate next question
        question = self._generate_slot_question(pending_slots[0], schema_id)
        slot_filling_state["question"] = question
        return {
            "slot_filling_state": slot_filling_state,
            "session_phase": SessionPhase.SLOT_FILLING,
        }

    def _parse_slot_from_reply(self, user_reply: str) -> str | None:
        """Extract a slot value from the user's reply (heuristic)."""
        text = user_reply.strip()
        return text if text else None

    def _generate_slot_question(self, slot_name: str, schema_id: str) -> str:
        """Look up ask_question for the given slot from the schema."""
        from deerflow.va.schema.registry import VA_SCHEMA_REGISTRY

        for schema in VA_SCHEMA_REGISTRY.values():
            if schema.schema_id == schema_id:
                for slot in schema.slots:
                    if slot.name == slot_name:
                        return slot.ask_question or f"请提供 {slot_name} 的值"
        return f"请提供 {slot_name} 的值"

    # ------------------------------------------------------------------
    # Main run loop
    # ------------------------------------------------------------------

    def run(
        self,
        query: str,
        thread_id: str,
        state: dict[str, Any] | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Execute a complete single-turn VA dialog.

        Steps:
        1. new_turn  – generate IDs, load memory/profile
        2. decide_routing  – determine what to run
        3. Router (if needed)
        4. Planner (if needed)
        5. Execute tasks (if plan_status=READY)
        6. Update memory and user profile
        7. finalize_turn
        8. Return (response_text, updated_state)

        Args:
            query: The user's input text.
            thread_id: The dialog thread identifier.
            state: Optional existing VA state to continue from.

        Returns:
            Tuple of (response_text, updated_state).
        """
        if state is None:
            state = self._empty_state(thread_id)

        # Inject user query into messages
        from langchain_core.messages import HumanMessage

        state = dict(state)
        messages = list(state.get("messages", []))
        messages.append(HumanMessage(content=query))
        state["messages"] = messages

        # Step 1: new_turn
        state.update(self.new_turn(thread_id, state))

        # Step 2: routing decision
        routing = self.decide_routing(state)
        run_router: bool = routing["run_router"]
        run_planner: bool = routing["run_planner"]

        response_text = ""

        # Handle slot-filling reply first
        if state.get("session_phase") == SessionPhase.SLOT_FILLING:
            state.update(self.process_slot_filling_reply(query, state))
            if state.get("session_phase") != SessionPhase.PLANNING:
                # Still filling slots; return the question
                sf_state = state.get("slot_filling_state") or {}
                response_text = sf_state.get("question", "请继续补充信息")
                state.update(self.finalize_turn(state))
                return response_text, state

        # Step 3: Router
        if run_router:
            state.update(self._router.route(state))

        # Check for immediate clarification needed
        router_result = state.get("router_result") or {}
        if router_result.get("clarification_needed"):
            clarification = self._clarification_handler.make_intent_clarification(router_result)
            response_text = clarification.question
            state["session_phase"] = SessionPhase.CLARIFYING
            state.update(self.finalize_turn(state))
            return response_text, state

        # NO_CAPABILITY from Router
        if router_result.get("intent") == "NO_CAPABILITY":
            cap_result = self.handle_no_capability(state)
            response_text = cap_result.get("response", "抱歉，我无法处理该请求。")
            state["session_phase"] = SessionPhase.DONE
            state.update(self.finalize_turn(state))
            return response_text, state

        # Step 4: Planner
        if run_planner:
            intent = router_result.get("intent", "")
            sub_intent = router_result.get("sub_intent", "")
            if intent == "COMPLEX":
                state.update(self._planner.plan_with_llm(state))
            else:
                state.update(self._planner.plan(state))

        plan_result = state.get("plan_result") or {}
        plan_status = plan_result.get("plan_status", "NO_CAPABILITY")

        if plan_status == "SLOT_FILLING":
            sf_state = state.get("slot_filling_state") or {}
            response_text = sf_state.get("question", plan_result.get("slot_filling_question", "请补充信息"))
            state["session_phase"] = SessionPhase.SLOT_FILLING
            state["intent_locked"] = True
            state.update(self.finalize_turn(state))
            return response_text, state

        if plan_status == "NO_CAPABILITY":
            response_text = plan_result.get("no_capability_message", "抱歉，我目前没有执行该操作的能力。")
            state["session_phase"] = SessionPhase.DONE
            state.update(self.finalize_turn(state))
            return response_text, state

        # Step 5: Execute tasks
        task_list = state.get("task_list") or []
        response_text = self._execute_task(task_list, state)

        # Step 6: Update memory and user profile
        self._post_turn_updates(state, plan_result)

        # Step 7: finalize_turn
        state.update(self.finalize_turn(state))

        return response_text, state

    # ------------------------------------------------------------------
    # Task execution
    # ------------------------------------------------------------------

    def _execute_task(
        self, task_list: list[dict[str, Any]], state: dict[str, Any]
    ) -> str:
        """Dispatch tasks from the task list.

        For llm_direct capability: call the LLM directly.
        For tool capability: call web_search or other tools directly.
        For others: return a placeholder response.
        """
        if not task_list:
            return "任务已规划，但没有可执行的任务项。"

        responses: list[str] = []
        for task in task_list:
            cap_type = task.get("capability_type", "")
            cap_name = task.get("capability_name", "")

            if cap_type == "llm_direct":
                resp = self._exec_llm_direct(state)
                responses.append(resp)
            elif cap_type == "tool" and cap_name == "web_search":
                resp = self._exec_web_search(task)
                responses.append(resp)
            else:
                responses.append(
                    f"能力 [{cap_type}/{cap_name}] 已规划，请接入实际执行层以完成：{task.get('description', '')}"
                )

        return "\n\n".join(responses) if responses else "任务已规划完成。"

    def _exec_llm_direct(self, state: dict[str, Any]) -> str:
        """Execute an llm_direct task by calling the LLM with the last HumanMessage."""
        from deerflow.models import create_chat_model

        messages = state.get("messages", [])
        query = ""
        for msg in reversed(messages):
            content = getattr(msg, "content", "")
            msg_type = getattr(msg, "type", "")
            if msg_type == "human":
                if isinstance(content, list):
                    query = " ".join(
                        c.get("text", "") if isinstance(c, dict) else str(c) for c in content
                    )
                else:
                    query = str(content)
                break

        if not query:
            query = "请回答用户的问题"

        try:
            model = create_chat_model(thinking_enabled=False)
            response = model.invoke(query)
            content = getattr(response, "content", str(response))
            if isinstance(content, list):
                content = " ".join(
                    c.get("text", "") if isinstance(c, dict) else str(c) for c in content
                )
            return str(content)
        except Exception:
            logger.exception("DialogManager._exec_llm_direct failed")
            return "很抱歉，LLM 直接回答失败，请稍后重试。"

    def _exec_web_search(self, task: dict[str, Any]) -> str:
        """Execute a web_search tool task."""
        workflow = task.get("workflow", [])
        if not workflow:
            return "网页搜索任务已规划，但缺少工作流步骤。"

        # Extract query from first step params
        first_step = workflow[0]
        params = first_step.get("params", {})
        query = params.get("q", "")
        if not query:
            return "网页搜索任务已规划，但缺少搜索关键词。"

        try:
            from deerflow.tools.tools import get_available_tools

            tools = get_available_tools()
            web_search_tool = next((t for t in tools if getattr(t, "name", "") == "web_search"), None)
            if web_search_tool is None:
                return f"网页搜索工具未注册，搜索关键词: {query}"
            result = web_search_tool.invoke({"query": query})
            return str(result)
        except Exception:
            logger.exception("DialogManager._exec_web_search failed")
            return f"网页搜索执行失败，关键词: {query}"

    # ------------------------------------------------------------------
    # Post-turn updates
    # ------------------------------------------------------------------

    def _post_turn_updates(
        self, state: dict[str, Any], plan_result: dict[str, Any]
    ) -> None:
        """Update memory and user profile after a successful task execution."""
        # User profile update
        try:
            from deerflow.va.user_profile.updater import UserProfileUpdater

            updater = UserProfileUpdater()
            router_result = state.get("router_result") or {}
            task_list = state.get("task_list") or []
            for task in task_list:
                schema_id = ""
                resolved_slots = task.get("resolved_slots", {})
                # Infer schema_id from intent/sub_intent
                intent = router_result.get("intent", "")
                sub_intent = router_result.get("sub_intent", "")
                schema = lookup_schema(intent, sub_intent)
                if schema:
                    schema_id = schema.schema_id
                updater.update_from_execution_result(schema_id, resolved_slots, {})
        except Exception:
            logger.debug("DialogManager: user profile update failed", exc_info=True)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _empty_state(thread_id: str) -> dict[str, Any]:
        """Create a minimal empty VA state for a new session."""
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
