"""VA Schema registry: all registered VA task schemas and helper functions."""

from __future__ import annotations

from deerflow.va.schema.types import SlotDefinition, VATaskSchema, WorkflowStep

# ---------------------------------------------------------------------------
# QUICK_CMD / CALL
# ---------------------------------------------------------------------------
SCHEMA_CALL = VATaskSchema(
    schema_id="quick_cmd.call",
    intent="QUICK_CMD",
    sub_intent="CALL",
    name="打电话",
    description="通过联系人姓名或电话号码拨打语音或视频电话",
    capability_type="skill",
    capability_name="phone_call",
    slots=[
        SlotDefinition(
            name="contact_name",
            description="联系人姓名",
            required=True,
            slot_type="str",
            source_hint="user_profile.quick_contacts",
            ask_question="请问您要打给谁？",
        ),
        SlotDefinition(
            name="phone_number",
            description="联系人电话号码",
            required=False,
            slot_type="phone",
            source_hint="user_profile.quick_contacts[contact_name]",
        ),
        SlotDefinition(
            name="call_type",
            description="通话类型",
            required=False,
            slot_type="enum",
            enum_values=["voice", "video"],
            default="voice",
        ),
    ],
    workflow=[
        WorkflowStep(
            step=1,
            action="lookup_contact",
            params_template={"name": "{{contact_name}}"},
            expected_output="contact_info",
        ),
        WorkflowStep(
            step=2,
            action="make_call",
            params_template={"number": "{{phone_number}}", "type": "{{call_type}}"},
            expected_output="call_result",
            condition="phone_number != null",
        ),
    ],
)

# ---------------------------------------------------------------------------
# QUICK_CMD / WEATHER
# ---------------------------------------------------------------------------
SCHEMA_WEATHER = VATaskSchema(
    schema_id="quick_cmd.weather",
    intent="QUICK_CMD",
    sub_intent="WEATHER",
    name="查天气",
    description="查询指定城市和日期的天气信息",
    capability_type="tool",
    capability_name="web_search",
    slots=[
        SlotDefinition(
            name="location",
            description="查询天气的城市或地点",
            required=True,
            slot_type="str",
            source_hint="user_profile.city",
            ask_question="请问查哪个城市的天气？",
        ),
        SlotDefinition(
            name="date",
            description="查询日期",
            required=False,
            slot_type="enum",
            enum_values=["today", "tomorrow", "week"],
            default="today",
        ),
        SlotDefinition(
            name="weather_type",
            description="天气信息类型",
            required=False,
            slot_type="enum",
            enum_values=["temperature", "forecast", "air_quality", "all"],
            default="all",
        ),
    ],
    workflow=[
        WorkflowStep(
            step=1,
            action="web_search",
            params_template={"q": "{{location}} {{date}} 天气 {{weather_type}}"},
            expected_output="weather_result",
        ),
        WorkflowStep(
            step=2,
            action="format_weather_response",
            params_template={"raw": "{{weather_result}}", "location": "{{location}}"},
            expected_output="formatted_weather",
        ),
    ],
)

# ---------------------------------------------------------------------------
# QUICK_CMD / PC_SETTING
# ---------------------------------------------------------------------------
SCHEMA_PC_SETTING = VATaskSchema(
    schema_id="quick_cmd.pc_setting",
    intent="QUICK_CMD",
    sub_intent="PC_SETTING",
    name="电脑设置",
    description="调整电脑系统设置，如音量、亮度、WiFi等",
    capability_type="skill",
    capability_name="system_control",
    slots=[
        SlotDefinition(
            name="setting_type",
            description="要调整的设置项",
            required=True,
            slot_type="enum",
            enum_values=["volume", "brightness", "wifi", "bluetooth", "display", "sleep", "dnd"],
            ask_question="请问要调整哪项设置？",
        ),
        SlotDefinition(
            name="action",
            description="操作类型",
            required=True,
            slot_type="enum",
            enum_values=["set", "increase", "decrease", "toggle", "on", "off"],
            ask_question="是打开、关闭还是调整到某个值？",
        ),
        SlotDefinition(
            name="value",
            description="设置目标值（数值）",
            required=False,
            slot_type="int",
            source_hint="ask_user if action==set",
            ask_question="请问要设置到多少？",
        ),
    ],
    workflow=[
        WorkflowStep(
            step=1,
            action="execute_system_command",
            params_template={
                "setting": "{{setting_type}}",
                "action": "{{action}}",
                "value": "{{value}}",
            },
            expected_output="command_result",
        ),
    ],
)

# ---------------------------------------------------------------------------
# QUICK_CMD / OPEN_URL
# ---------------------------------------------------------------------------
SCHEMA_OPEN_URL = VATaskSchema(
    schema_id="quick_cmd.open_url",
    intent="QUICK_CMD",
    sub_intent="OPEN_URL",
    name="打开网页",
    description="在浏览器中打开指定网址或网站",
    capability_type="tool",
    capability_name="open_browser",
    slots=[
        SlotDefinition(
            name="url_or_name",
            description="网址或网站名称",
            required=True,
            slot_type="url",
            source_hint="user_profile.favorite_sites",
            ask_question="请问要打开哪个网址或网站？",
        ),
        SlotDefinition(
            name="browser",
            description="使用的浏览器",
            required=False,
            slot_type="enum",
            enum_values=["default", "chrome", "safari", "firefox"],
            default="default",
        ),
        SlotDefinition(
            name="new_tab",
            description="是否在新标签页中打开",
            required=False,
            slot_type="bool",
            default=True,
        ),
    ],
    workflow=[
        WorkflowStep(
            step=1,
            action="resolve_url",
            params_template={"name_or_url": "{{url_or_name}}"},
            expected_output="resolved_url",
        ),
        WorkflowStep(
            step=2,
            action="open_url_in_browser",
            params_template={
                "url": "{{resolved_url}}",
                "browser": "{{browser}}",
                "new_tab": "{{new_tab}}",
            },
            expected_output="open_result",
        ),
    ],
)

# ---------------------------------------------------------------------------
# SEARCH / IMAGE_SEARCH
# ---------------------------------------------------------------------------
SCHEMA_IMAGE_SEARCH = VATaskSchema(
    schema_id="search.image",
    intent="SEARCH",
    sub_intent="IMAGE_SEARCH",
    name="图片搜索",
    description="搜索指定关键词的图片",
    capability_type="subagent",
    capability_name="general-purpose",
    slots=[
        SlotDefinition(
            name="keywords",
            description="搜索关键词",
            required=True,
            slot_type="str",
            ask_question="请问要搜索什么图片？",
        ),
        SlotDefinition(
            name="style",
            description="图片风格",
            required=False,
            slot_type="enum",
            enum_values=["photo", "illustration", "vector", "gif", "all"],
            default="all",
        ),
        SlotDefinition(
            name="count",
            description="返回图片数量",
            required=False,
            slot_type="int",
            default=10,
        ),
        SlotDefinition(
            name="safe_search",
            description="是否开启安全搜索",
            required=False,
            slot_type="bool",
            default=True,
        ),
    ],
    workflow=[
        WorkflowStep(
            step=1,
            action="web_search",
            params_template={"q": "{{keywords}} {{style}} 图片", "type": "image"},
            expected_output="image_results",
        ),
        WorkflowStep(
            step=2,
            action="format_image_results",
            params_template={"results": "{{image_results}}", "count": "{{count}}"},
            expected_output="formatted_images",
        ),
    ],
)

# ---------------------------------------------------------------------------
# SEARCH / TEXT_SEARCH
# ---------------------------------------------------------------------------
SCHEMA_TEXT_SEARCH = VATaskSchema(
    schema_id="search.text",
    intent="SEARCH",
    sub_intent="TEXT_SEARCH",
    name="文本搜索",
    description="在互联网上搜索文本内容",
    capability_type="tool",
    capability_name="web_search",
    slots=[
        SlotDefinition(
            name="keywords",
            description="搜索关键词",
            required=True,
            slot_type="str",
            ask_question="请问要搜索什么内容？",
        ),
        SlotDefinition(
            name="source_type",
            description="内容来源类型",
            required=False,
            slot_type="enum",
            enum_values=["news", "academic", "blog", "all"],
            default="all",
        ),
        SlotDefinition(
            name="time_range",
            description="时间范围",
            required=False,
            slot_type="enum",
            enum_values=["day", "week", "month", "year", "all"],
            default="all",
        ),
        SlotDefinition(
            name="language",
            description="语言偏好",
            required=False,
            slot_type="str",
            default="zh",
            source_hint="user_profile.language",
        ),
    ],
    workflow=[
        WorkflowStep(
            step=1,
            action="web_search",
            params_template={
                "q": "{{keywords}}",
                "type": "{{source_type}}",
                "tbs": "{{time_range}}",
                "lr": "{{language}}",
            },
            expected_output="search_results",
        ),
    ],
)

# ---------------------------------------------------------------------------
# SEARCH / WEB_SEARCH
# ---------------------------------------------------------------------------
SCHEMA_WEB_SEARCH = VATaskSchema(
    schema_id="search.web",
    intent="SEARCH",
    sub_intent="WEB_SEARCH",
    name="网页搜索",
    description="在互联网上搜索网页",
    capability_type="tool",
    capability_name="web_search",
    slots=[
        SlotDefinition(
            name="keywords",
            description="搜索关键词",
            required=True,
            slot_type="str",
            ask_question="请问要搜索什么？",
        ),
        SlotDefinition(
            name="site",
            description="限定搜索的网站",
            required=False,
            slot_type="str",
            default="",
        ),
        SlotDefinition(
            name="count",
            description="返回结果数量",
            required=False,
            slot_type="int",
            default=5,
        ),
        SlotDefinition(
            name="fetch_content",
            description="是否抓取网页内容",
            required=False,
            slot_type="bool",
            default=False,
        ),
    ],
    workflow=[
        WorkflowStep(
            step=1,
            action="web_search",
            params_template={"q": "{{keywords}} {{site}}", "num": "{{count}}"},
            expected_output="web_results",
        ),
        WorkflowStep(
            step=2,
            action="web_fetch",
            params_template={"urls": "{{web_results.top_urls}}"},
            expected_output="fetched_content",
            condition="fetch_content == true",
        ),
    ],
)

# ---------------------------------------------------------------------------
# KNOWLEDGE_QA
# ---------------------------------------------------------------------------
SCHEMA_KNOWLEDGE_QA = VATaskSchema(
    schema_id="knowledge.qa",
    intent="KNOWLEDGE_QA",
    sub_intent="",
    name="知识问答",
    description="回答各类知识性问题",
    capability_type="llm_direct",
    capability_name="lead_agent",
    slots=[
        SlotDefinition(
            name="topic",
            description="问题涉及的主题领域",
            required=False,
            slot_type="str",
        ),
        SlotDefinition(
            name="question_clarity",
            description="问题清晰度评估",
            required=False,
            slot_type="enum",
            enum_values=["clear", "ambiguous", "contradictory", "incomplete"],
        ),
    ],
    workflow=[
        WorkflowStep(
            step=1,
            action="llm_answer",
            params_template={"query": "{{original_query}}", "topic": "{{topic}}"},
            expected_output="answer",
        ),
    ],
    planner_hint="若 question_clarity != clear，跳过执行，直接输出澄清问题",
)

# ---------------------------------------------------------------------------
# CHITCHAT
# ---------------------------------------------------------------------------
SCHEMA_CHITCHAT = VATaskSchema(
    schema_id="chitchat",
    intent="CHITCHAT",
    sub_intent="",
    name="闲聊",
    description="与用户进行日常闲聊对话",
    capability_type="llm_direct",
    capability_name="lead_agent",
    slots=[],
    workflow=[
        WorkflowStep(
            step=1,
            action="llm_chat",
            params_template={"query": "{{original_query}}"},
            expected_output="chat_response",
        ),
    ],
)

# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
VA_SCHEMA_REGISTRY: dict[tuple[str, str], VATaskSchema] = {
    ("QUICK_CMD", "CALL"): SCHEMA_CALL,
    ("QUICK_CMD", "WEATHER"): SCHEMA_WEATHER,
    ("QUICK_CMD", "PC_SETTING"): SCHEMA_PC_SETTING,
    ("QUICK_CMD", "OPEN_URL"): SCHEMA_OPEN_URL,
    ("SEARCH", "IMAGE_SEARCH"): SCHEMA_IMAGE_SEARCH,
    ("SEARCH", "TEXT_SEARCH"): SCHEMA_TEXT_SEARCH,
    ("SEARCH", "WEB_SEARCH"): SCHEMA_WEB_SEARCH,
    ("KNOWLEDGE_QA", ""): SCHEMA_KNOWLEDGE_QA,
    ("CHITCHAT", ""): SCHEMA_CHITCHAT,
}


def lookup_schema(intent: str, sub_intent: str) -> VATaskSchema | None:
    """Look up a VA task schema by intent and sub-intent.

    Args:
        intent: The top-level intent (e.g. "QUICK_CMD", "SEARCH").
        sub_intent: The sub-intent (e.g. "CALL", "WEATHER"). Pass "" for intents
                    that have no sub-intent (KNOWLEDGE_QA, CHITCHAT).

    Returns:
        The matching VATaskSchema, or None if not found.
    """
    return VA_SCHEMA_REGISTRY.get((intent, sub_intent))


def get_router_capability_summary() -> str:
    """Return a concise capability summary (name + description) for the Router prompt.

    Returns:
        A formatted string listing each registered schema's name and description.
    """
    lines: list[str] = []
    for (intent, sub_intent), schema in VA_SCHEMA_REGISTRY.items():
        key = f"{intent}/{sub_intent}" if sub_intent else intent
        lines.append(f"- [{key}] {schema.name}: {schema.description}")
    return "\n".join(lines)


def get_planner_schema_detail(intent: str, sub_intent: str) -> str:
    """Return detailed schema information (including slots) for the Planner prompt.

    Args:
        intent: The top-level intent.
        sub_intent: The sub-intent.

    Returns:
        A formatted string with schema details, or an empty string if not found.
    """
    schema = lookup_schema(intent, sub_intent)
    if schema is None:
        return ""

    lines: list[str] = [
        f"Schema ID: {schema.schema_id}",
        f"Name: {schema.name}",
        f"Description: {schema.description}",
        f"Capability: {schema.capability_type} / {schema.capability_name}",
        "",
        "Slots:",
    ]
    for slot in schema.slots:
        req_label = "必填" if slot.required else "选填"
        slot_line = f"  - {slot.name} ({req_label}, {slot.slot_type}): {slot.description}"
        if slot.enum_values:
            slot_line += f" [枚举: {', '.join(slot.enum_values)}]"
        if slot.default is not None:
            slot_line += f" [默认: {slot.default}]"
        if slot.source_hint:
            slot_line += f" [来源提示: {slot.source_hint}]"
        if slot.ask_question:
            slot_line += f" [追问: {slot.ask_question}]"
        lines.append(slot_line)

    lines.append("")
    lines.append("Workflow:")
    for step in schema.workflow:
        cond_str = f" [条件: {step.condition}]" if step.condition else ""
        lines.append(f"  Step {step.step}: {step.action}{cond_str}")
        lines.append(f"    参数: {step.params_template}")
        lines.append(f"    预期输出: {step.expected_output}")

    if schema.planner_hint:
        lines.append("")
        lines.append(f"Planner提示: {schema.planner_hint}")

    return "\n".join(lines)
