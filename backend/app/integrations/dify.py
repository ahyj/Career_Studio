"""封装 Dify Workflow HTTP 调用；只传 A0 快照，不访问本地数据源。"""
import json
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.core.config import settings

# 已登记的 workflow 映射：逻辑名 → Dify workflow id。
# 设置页状态、连接测试与 run() 共用这一份映射，避免三处各写一份后漂移。
WORKFLOW_IDS = {
    "suggest": "suggest_v1",
    "audit": "fact_audit_v1",
    "jd_extract": "jd_extract_v1",
    "compare": "compare_v1",
    # V1.5 内容工作流：求职信 A10 / 面试准备 A9 / 资料补全 A4。
    "cover": "cover_v1",
    "interview": "interview_v1",
    "profile": "profile_v1",
    "content_audit": "content_audit_v1",
}

# 内容工作流 fallback 标记：Dify 未配置或失败时写入 warnings，前端据此提示。
AI_FALLBACK = "ai_fallback"


def resolve_workflow(workflow):
    """把逻辑名或 workflow id 归一为已登记的 workflow id；未知返回 None。"""
    if workflow in WORKFLOW_IDS.values():
        return workflow
    return WORKFLOW_IDS.get(workflow)


def workflow_config(workflow):
    """返回 workflow 的 (api_key, version, published, evaluated)；未登记返回 None。

    配置只来自环境变量（settings）；调用方不得把 Key 写回数据库或响应。
    同时接受逻辑名（cover）与 workflow id（cover_v1），避免调用方各自记一套映射。
    """
    workflow = resolve_workflow(workflow) or workflow
    return {
        "suggest_v1": (settings.dify_suggest_api_key, settings.dify_suggest_version, settings.dify_suggest_published, settings.dify_suggest_evaluated),
        "fact_audit_v1": (settings.dify_audit_api_key, settings.dify_audit_version, settings.dify_audit_published, settings.dify_audit_evaluated),
        # WF-02 目前没有调用方；先登记映射，接入 JD 提取时直接可用。
        "jd_extract_v1": (settings.dify_jd_extract_api_key, settings.dify_jd_extract_version, settings.dify_jd_extract_published, settings.dify_jd_extract_evaluated),
        "compare_v1": (settings.dify_compare_api_key, settings.dify_compare_version, settings.dify_compare_published, settings.dify_compare_evaluated),
        "cover_v1": (settings.dify_cover_api_key, settings.dify_cover_version, settings.dify_cover_published, settings.dify_cover_evaluated),
        "interview_v1": (settings.dify_interview_api_key, settings.dify_interview_version, settings.dify_interview_published, settings.dify_interview_evaluated),
        "profile_v1": (settings.dify_profile_api_key, settings.dify_profile_version, settings.dify_profile_published, settings.dify_profile_evaluated),
        "content_audit_v1": (settings.dify_content_audit_api_key, settings.dify_content_audit_version, settings.dify_content_audit_published, settings.dify_content_audit_evaluated),
    }.get(workflow)


def workflow_configured(workflow):
    """workflow 是否具备“Key + 版本 + 已发布 + 已评估”四要素。

    内容类工作流（cover/interview/profile）用它判断是否尝试 Dify；缺任一要素
    就走确定性 fallback，不能因为只配了 Key 就把用户请求发出去。
    base_url 不在这里判断：真实 DifyClient 会在 run() 里再校验并抛 ai_disabled。
    """
    configured = workflow_config(workflow)
    if configured is None:
        return False
    api_key, version, published, evaluated = configured
    return bool(api_key and version and published and evaluated)


class DifyError(Exception):
    """Dify 未配置、超时或返回无效响应时抛出的固定错误。"""

    def __init__(self, code="ai_provider_error"):
        self.code = code
        super().__init__(code)


def decode_result(value):
    """把 workflow 的 result 文本解析成 JSON。

    DeepSeek 在 Dify 里可能先输出 `<think>...</think>` 推理块或 Markdown fenced
    code，再给 JSON；这里只剥离外层包装，JSON 本身仍由 Pydantic 严格校验。
    """
    if not isinstance(value, str):
        return value
    text = value.strip()
    if "</think>" in text:
        text = text.rsplit("</think>", 1)[-1].strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text)


class DifyClient:
    """通过已发布 Workflow 执行同步阻塞调用；上层必须放入 Worker。"""

    def __init__(self, base_url=None, timeout=None):
        self.base_url = (base_url or settings.dify_base_url).rstrip("/")
        self.timeout = timeout or settings.dify_timeout_seconds
        # 最近一次调用的账本元数据；run_ai 会累加 token/记录 Dify 运行 ID。
        self.last_meta: dict = {}

    @staticmethod
    def _adapt_inputs(workflow: str, inputs: dict) -> dict:
        """把后端内部结构适配为 Dify Start 节点的 json_object 约束。

        为什么需要这一层：Dify 0.7 的 Start 变量没有数组类型，`items`/`source`
        只能声明为 json_object；后端内部仍用数组（与契约/评测一致），到 HTTP
        边界再包成 `{"items": [...]}`。A6 的 `instruction` 同理包成 `{"text": ...}`。
        这些包装只影响发给模型的 JSON 结构，不影响落库/契约；已在 real smoke 验证
        WF-04 与 A6 都能按包装后的输入正常产出。
        """
        data = dict(inputs)
        if workflow == "suggest_v1":
            if isinstance(data.get("items"), list):
                data["items"] = {"items": data["items"]}
        elif workflow == "fact_audit_v1":
            if isinstance(data.get("source"), list):
                data["source"] = {"items": data["source"]}
            if isinstance(data.get("instruction"), str):
                data["instruction"] = {"text": data["instruction"]}
        elif workflow in {"cover_v1", "interview_v1", "profile_v1"}:
            # A10/A9/A4 的 Start 变量同样只能声明 json_object：调用方按契约传数组时
            # 在 HTTP 边界包成对象，避免 Dify 0.7 参数校验拒绝裸数组。
            # instruction 在这三套 DSL 中是 paragraph（字符串），不能再包成 {"text"}。
            for key in ("resume", "job", "match"):
                if isinstance(data.get(key), list):
                    data[key] = {"items": data[key]}
        elif workflow == "content_audit_v1":
            # content 是 json_object、instruction 是 paragraph；都不需要包装。
            pass
        # json_object 可选字段传 null 会被 Dify 参数校验拒绝；None 直接省略。
        return {key: value for key, value in data.items() if value is not None}

    def run(self, workflow, inputs):
        configured = workflow_config(workflow)
        if configured is None:
            raise DifyError("ai_workflow_unavailable")
        api_key, version, published, evaluated = configured
        if not self.base_url or not api_key or not version or not published or not evaluated:
            raise DifyError("ai_disabled")
        payload = json.dumps({"inputs": self._adapt_inputs(workflow, inputs), "response_mode": "blocking", "user": "career-studio"}).encode()
        request = Request(f"{self.base_url}/workflows/run", data=payload, headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}, method="POST")
        for attempt in range(2):
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    result = json.loads(response.read())
                if result.get("data", {}).get("status") != "succeeded":
                    raise DifyError()
                outputs = result["data"]["outputs"]
                value = outputs.get("result", outputs.get("text", outputs))
                data = result.get("data", {})
                self.last_meta = {
                    # Dify 响应不保证返回具体模型名；用 provider 级 fallback，避免账本为空。
                    "model": data.get("model") or "dify",
                    "tokens": int(data.get("total_tokens") or 0),
                    "engine_run_id": data.get("workflow_run_id") or data.get("id") or "",
                }
                return decode_result(value)
            except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, KeyError, TypeError, DifyError) as exc:
                if attempt == 0 and isinstance(exc, (URLError, TimeoutError)):
                    time.sleep(0.2)
                    continue
                raise DifyError(exc.code if isinstance(exc, DifyError) else "ai_provider_error") from None

    def ping(self, workflow):
        """轻量连接测试：只请求 Dify /parameters，不发送任何用户数据。

        配置不全时与 run 一样抛 ai_disabled/ai_workflow_unavailable；
        网络、超时、非 2xx 或响应不是 JSON 统一抛 ai_connection_failed，
        避免把 Dify 原始报错（可能含内部信息）透给前端。
        """
        workflow = resolve_workflow(workflow)
        configured = workflow_config(workflow) if workflow else None
        if configured is None:
            raise DifyError("ai_workflow_unavailable")
        api_key, version, published, evaluated = configured
        if not self.base_url or not api_key or not version or not published or not evaluated:
            raise DifyError("ai_disabled")
        # 不传 inputs、不落库：连接测试只验证鉴权与地址可达，最小化外部数据面。
        request = Request(f"{self.base_url}/parameters?user=career-studio", headers={"Authorization": f"Bearer {api_key}"}, method="GET")
        try:
            with urlopen(request, timeout=self.timeout) as response:
                if getattr(response, "status", 200) >= 400:
                    raise DifyError("ai_connection_failed")
                json.loads(response.read())
        except DifyError:
            raise
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError):
            raise DifyError("ai_connection_failed") from None
        return {"workflow": workflow}


def _mock_items(value, key="items"):
    """Mock 输入兼容“对象 + items”与裸数组两种形态，避免夹具因调用方包装方式不同而崩。"""
    if isinstance(value, dict):
        return value.get(key) or []
    return value if isinstance(value, list) else []


class MockDifyClient:
    """返回固定契约夹具；仅测试和本地演示可显式注入。

    none_first_item：为 True 时把第一条建议的 suggestion_type 置为 "none"，
    其余字段仍与快照一致（before_text/after_text 原样、evidence_ids 含 item_id），
    用于覆盖“none 从 Dify 输出到落库、再到人工决定”的完整链路。
    默认 False，保持既有夹具输出不变。
    """

    def __init__(self, none_first_item=False):
        self.none_first_item = none_first_item
        self.last_meta = {"model": "mock", "tokens": 0, "engine_run_id": "mock-run"}

    def run(self, workflow, inputs):
        self.last_meta = {"model": "mock", "tokens": 0, "engine_run_id": f"mock-{workflow}"}
        if workflow == "suggest_v1":
            suggestions = []
            for item in inputs["items"]:
                field = next((key for key, value in item["data"].items() if isinstance(value, str)), None)
                if field:
                    value = item["data"][field]
                    suggestion_type = "none" if self.none_first_item and not suggestions else "rewrite"
                    suggestions.append({"item_id": item["id"], "field": field, "suggestion_type": suggestion_type, "before_text": value, "after_text": value, "rationale": "Mock 示例保留原文，供审核流程演示。", "evidence_ids": [item["id"]], "risk_level": "low", "fact_adding": False})
            return {"suggestions": suggestions, "questions": [], "no_suggestion": []}
        if workflow == "fact_audit_v1":
            return {"status": "passed", "violations": []}
        if workflow == "jd_extract_v1":
            jd_text = inputs.get("jd_text", "")
            source = "Python" if "Python" in jd_text else (jd_text[:20] or "JD")
            return {
                "requirements": [
                    {
                        "category": "skill",
                        "text": "Python",
                        "weight": 3,
                        "required": True,
                        "source_quote": source,
                        "confidence": "medium",
                        "needs_review": True,
                    }
                ],
                "ambiguities": [],
                "warnings": ["Mock 提取结果，仅用于流程测试"],
            }
        if workflow == "compare_v1":
            items = (inputs.get("matches") or {}).get("items") or []
            return {
                "summary": "Mock 对比摘要：仅用于流程测试，不构成排名。",
                "priorities": [{"match_id": item["match_id"], "reason": "Mock 指标对比"} for item in items[:3]],
                "caveats": ["Mock 输出，不是真实模型结论"],
            }
        if workflow == "cover_v1":
            # Mock 只引用真实传入的 ID，供严格 Schema 与来源校验链路复用。
            resume_items = _mock_items(inputs.get("resume"))
            requirements = _mock_items(inputs.get("job"), "requirements")
            paragraphs = []
            if resume_items:
                paragraphs.append({
                    "text": "Mock 求职信：这段基于已确认的简历事实。",
                    "source_item_ids": [resume_items[0]["id"]],
                    "source_requirement_ids": [],
                })
            if requirements:
                paragraphs.append({
                    "text": "Mock 求职信：这段回应岗位要求。",
                    "source_item_ids": [],
                    "source_requirement_ids": [requirements[0]["id"]],
                })
            if not paragraphs:
                paragraphs.append({"text": "Mock 求职信：当前没有可引用的事实。", "source_item_ids": [], "source_requirement_ids": []})
            return {"paragraphs": paragraphs, "caveats": ["Mock 输出，仅用于流程测试"]}
        if workflow == "interview_v1":
            resume_items = _mock_items(inputs.get("resume"))
            requirements = _mock_items(inputs.get("job"), "requirements")
            empty_star = {"situation": "", "task": "", "action": "", "result": ""}
            questions = [
                {
                    "question": f"Mock 问题：请介绍条目「{item.get('type', '经历')}」中的真实经历。",
                    "evidence_ids": [item["id"]],
                    "star": empty_star,
                    "need_fact": True,
                }
                for item in resume_items[:2]
            ]
            questions.extend(
                {
                    "question": f"Mock 问题：请准备能证明「{requirement.get('text', '该要求')}」的案例。",
                    "evidence_ids": [requirement["id"]],
                    "star": empty_star,
                    "need_fact": True,
                }
                for requirement in requirements[:1]
            )
            if not questions:
                questions.append({"question": "Mock 问题：请介绍一段真实经历。", "evidence_ids": [], "star": empty_star, "need_fact": True})
            return {"questions": questions, "weaknesses": ["Mock 输出：需要补充真实细节。"]}
        if workflow == "profile_v1":
            # 只对缺口提问；requirement_text/status 原样取输入，避免 Mock 自己编事实。
            items = _mock_items(inputs.get("match"))
            questions = [
                {
                    "requirement_id": item["requirement_id"],
                    "requirement_text": item["requirement_text"],
                    "question": f"Mock 问题：请补充你在「{item['requirement_text']}」方面的真实经历或证据。",
                    "status": item["status"],
                }
                for item in items
                if item.get("status") in {"missing_evidence", "unknown"}
            ]
            return {"questions": questions}
        if workflow == "content_audit_v1":
            # Mock 审计默认通过；需要测 blocked 的用例显式注入自己的 client。
            return {"status": "passed", "violations": []}
        raise DifyError("ai_workflow_unavailable")


def configured_client():
    """生产路径固定 Dify；Mock 只能由调用方显式传入。"""
    if settings.ai_provider == "mock":
        return MockDifyClient()
    if settings.ai_provider != "dify":
        raise DifyError("ai_disabled")
    return DifyClient()
