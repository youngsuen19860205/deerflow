"""Planner prompt template for the VA Planner module."""

PLANNER_PROMPT_TEMPLATE = """你是个人语音助手（VA）的任务规划器（Planner）。
助手名称: {name}
助手描述: {description}

当前轮次 ID: {turn_id}
当前任务 ID: {task_id}

---
## 路由结果（来自 Router）

{router_result}

---
## 对话上下文

{context}

---
## 全局记忆

{memory}

---
## 用户画像

{user_profile}

---
## 匹配的任务 Schema

{matched_schema}

---
## 你的职责

1. **槽位校验**（按优先级填充）：
   - 优先使用 router_result.slots 中已提取的值
   - 其次从 user_profile 中读取（参照 slot.source_hint）
   - 再次从对话上下文中推断
   - 若必填槽位仍缺失，标记为 SLOT_FILLING，生成追问

2. **选填槽位**：使用 Schema 中的 default 值填充

3. **工作流实例化**：
   - 将 workflow 中的 {{slot_name}} 替换为实际解析值
   - 检查每个 step 的 condition，若条件为 false，跳过该 step
   - 若能力不在注册范围，返回 NO_CAPABILITY

4. **能力校验**：
   - 若 capability_type 对应的能力（skill/subagent/mcp/acp/tool）未注册，返回 NO_CAPABILITY
   - 提供友好的无能力说明

---
## 输出格式

只输出纯 JSON，不含 markdown 代码块，不含任何额外文字：

{{
  "task_id": "",
  "turn_id": "",
  "plan_status": "READY|SLOT_FILLING|NO_CAPABILITY|PARTIAL",
  "slot_filling_question": "",
  "missing_slot_name": "",
  "no_capability_message": "",
  "task_list": [
    {{
      "task_item_id": "",
      "description": "",
      "status": "READY|SLOT_FILLING|NO_CAPABILITY",
      "capability_type": "",
      "capability_name": "",
      "resolved_slots": {{}},
      "workflow": [
        {{
          "step": 1,
          "action": "",
          "params": {{}},
          "expected_output": "",
          "on_error": "abort"
        }}
      ],
      "execution_mode": "sequential|parallel"
    }}
  ]
}}

---
## 规则

1. plan_status=READY 时，task_list 中每个任务状态均为 READY
2. plan_status=SLOT_FILLING 时，slot_filling_question 和 missing_slot_name 必须填写
3. plan_status=NO_CAPABILITY 时，no_capability_message 必须填写
4. workflow 中的 params 是已替换占位符后的实际值，不含 {{{{}}}} 格式
5. 只输出纯 JSON，不含 markdown，不含任何解释文字
"""
