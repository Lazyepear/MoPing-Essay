# -*- coding: utf-8 -*-
"""AI 客户端：统一 OpenAI 兼容协议与 Gemini 原生协议。

对外主要接口::

    chat_text(provider, model, api_key, ...) -> str
    vision_extract(image_bytes, deepseek_api_key, preset_name='') -> dict
    parse_json_object(text) -> dict

所有网络请求都带“代理失败自动直连”兜底，避免 Windows 系统代理配置错误
导致整个批改流程不可用。
"""
from __future__ import annotations

import base64
import io
import json
import logging
import re
import threading
import time

import requests

from .config import HANDWRITING_KEYS, MAX_IMAGE_BYTES, get_provider

logger = logging.getLogger(__name__)

# 真实 API 模型映射：中转站与官方内部别名 → 实际 model id
CUN_MODEL_MAP = {
    "deepseek": "deepseek-v4.1-flash",
    "deepseek-pro": "deepseek-v4-pro",
    "deepseek-flash": "deepseek-v4-flash",
    "gemini": "gemini-3.5-flash",
    "gemini-pro": "gemini-2.5-pro",
    "claude": "claude-sonnet-5",
    "claude-sonnet": "claude-sonnet-5",
    "claude-opus": "claude-opus-5",
    "gpt": "gpt-6.1-sol",
    "gpt-4o": "gpt-5.6-sol",
    "grok": "grok-4.7",
    "qwen": "qwen3.8-max",
    "qwen-max": "qwen3.8-max",
    "kimi": "kimi-k3",
    "glm": "glm-5.3",
}

# DeepSeek 官方内部别名 → 实际模型
DEEPSEEK_OFFICIAL_MODEL_MAP = {
    "deepseek-v4-pro": "deepseek-v4-pro",
    "deepseek-pro": "deepseek-v4-pro",
    "deepseek-chat": "deepseek-v4-pro",
    "deepseek": "deepseek-v4-pro",
    "deepseek-flash": "deepseek-flash",
}

OPENROUTER_HEADERS = {
    "HTTP-Referer": "http://localhost",
    "X-Title": "MoPing Essay",
}


class AIError(RuntimeError):
    """AI 调用失败。"""

    def __init__(self, message: str, status: int | None = None, details: str = ""):
        super().__init__(message)
        self.status = status
        self.details = details


# ---------------------------------------------------------------------------
# 网络请求
# ---------------------------------------------------------------------------


# 每个线程一个 Session：批改并发可达 8 路，Session 本身不是线程安全的，
# 但连接复用能明显减少整批批改时的握手开销。
_thread_local = threading.local()
# 直连专用 Session（trust_env=False，不读系统/环境代理），同样按线程复用连接
_thread_local_direct = threading.local()

_SECRET_RE = re.compile(r"((?:api[_-]?key|key|token|secret)\s*[=:]\s*|Bearer\s+)[\w\-\.~+/]{6,}", re.I)

# 只有「连接没建立起来」的失败才安全重试：请求没送达上游，不会产生第二次计费
try:  # urllib3 是 requests 的依赖，用来识别被 requests 包了一层的连接错误
    from urllib3.exceptions import (
        ConnectTimeoutError as _U3ConnectTimeoutError,
        NewConnectionError as _U3NewConnectionError,
        ProxyError as _U3ProxyError,
        SSLError as _U3SSLError,
    )

    _CONNECT_STAGE_ERRORS: tuple = (
        requests.exceptions.SSLError,
        requests.exceptions.ConnectTimeout,
        _U3NewConnectionError,
        _U3ConnectTimeoutError,
        _U3ProxyError,
        _U3SSLError,
    )
except ImportError:  # pragma: no cover - 依赖缺失时只认 requests 自己的类型
    _CONNECT_STAGE_ERRORS = (requests.exceptions.SSLError, requests.exceptions.ConnectTimeout)


def _is_connect_stage(exc: BaseException) -> bool:
    """判断失败是否发生在连接建立阶段（沿异常链找 NewConnectionError / SSLError 等）。"""
    seen: set[int] = set()
    queue: list = [exc]
    while queue:
        current = queue.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, _CONNECT_STAGE_ERRORS):
            return True
        if isinstance(current, BaseException):
            queue.extend(current.args)
            queue.append(getattr(current, "reason", None))
            queue.append(current.__cause__)
            queue.append(current.__context__)
    return False


def _safe_error_text(exc: Exception | None) -> str:
    """抹掉异常消息里的密钥，避免随日志与前端回显泄露。"""
    return _SECRET_RE.sub(r"\1***", str(exc or ""))


def _session() -> requests.Session:
    session = getattr(_thread_local, "session", None)
    if session is None:
        session = requests.Session()
        _thread_local.session = session
    return session


def _direct_session() -> requests.Session:
    """直连专用 Session：忽略环境/系统代理，同时复用连接（批量批改时省掉重复 TLS 握手）。"""
    session = getattr(_thread_local_direct, "session", None)
    if session is None:
        session = requests.Session()
        session.trust_env = False
        _thread_local_direct.session = session
    return session


def _post_json(url: str, headers: dict, payload: dict, timeout=(15, 300), retries: int = 2) -> dict:
    """POST JSON；只在「连接未建立」时重试，避免重复计费。

    - 代理 / SSL / 连接类错误：请求没有送达上游，重试不会产生第二次计费，
      第一次失败后改直连，最多再试 ``retries`` 次；
    - 超时、响应中断、5xx：请求可能已被上游处理并计费，立即失败。
    """
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_error: Exception | None = None
    direct = False
    attempts = 0
    while attempts <= retries:
        attempts += 1
        try:
            if direct:
                response = _direct_session().post(url, headers=headers, data=body, timeout=timeout)
            else:
                response = _session().post(url, headers=headers, data=body, timeout=timeout)
        except requests.exceptions.RequestException as exc:
            if not _is_connect_stage(exc):
                # 超时、响应中断、连接被重置：请求可能已送达并计费，不重试
                raise AIError(f"网络请求失败：{_safe_error_text(exc)}") from exc
            last_error = exc
            if not direct:
                logger.warning("请求失败（可能是系统代理），改直连重试：%s", _safe_error_text(exc))
                direct = True
                continue
            logger.warning("连接失败（第 %d 次）：%s", attempts, _safe_error_text(exc))
            if attempts <= retries:
                time.sleep(1.5 * attempts)
            continue

        if response.status_code != 200:
            raise AIError(
                f"AI 服务返回 HTTP {response.status_code}",
                status=response.status_code,
                details=response.text[:800],
            )
        try:
            return response.json()
        except ValueError as exc:
            raise AIError("AI 服务返回的不是合法 JSON", details=response.text[:800]) from exc
    raise AIError(f"网络请求失败（已重试 {retries} 次）：{_safe_error_text(last_error)}")


def _extract_openai_content(data: dict, allow_reasoning_fallback: bool = True) -> str:
    try:
        choice = data["choices"][0]
        message = choice.get("message") or {}
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict)
            )
        if not content and allow_reasoning_fallback:
            content = message.get("reasoning_content") or ""
        finish = choice.get("finish_reason")
        if not str(content or "").strip():
            reasoning_len = len(str(message.get("reasoning_content") or ""))
            raise AIError(
                f"模型返回内容为空（finish_reason={finish}, reasoning_len={reasoning_len}），"
                "请尝试关闭思考模式或稍后重试。"
            )
        if finish == "length":
            raise AIError(
                f"模型输出被截断（finish_reason=length，已输出 {len(str(content))} 字符），"
                "请提高 max_tokens 或减少一次要求的输出量。"
            )
        return str(content)
    except (KeyError, IndexError, TypeError) as exc:
        raise AIError(
            "AI 服务返回结构异常",
            details=json.dumps(data, ensure_ascii=False)[:800],
        ) from exc


def _extract_gemini_content(data: dict) -> str:
    try:
        candidates = data.get("candidates") or []
        if not candidates:
            feedback = data.get("promptFeedback") or {}
            raise AIError(
                "Gemini 未返回候选内容"
                + (f"（{feedback.get('blockReason')}）" if feedback.get("blockReason") else "")
            )
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
        if not text.strip():
            raise AIError("Gemini 返回内容为空")
        return text
    except (KeyError, IndexError, TypeError) as exc:
        raise AIError(
            "Gemini 返回结构异常",
            details=json.dumps(data, ensure_ascii=False)[:800],
        ) from exc


# ---------------------------------------------------------------------------
# 文本对话
# ---------------------------------------------------------------------------


def resolve_model(provider_id: str, model: str) -> str:
    """把前端内部模型 id 映射为真实 API 模型 id。"""
    model = str(model or "").strip()
    if provider_id == "deepseek":
        return DEEPSEEK_OFFICIAL_MODEL_MAP.get(model, model)
    if provider_id == "cun":
        return CUN_MODEL_MAP.get(model, model)
    return model


def _model_supports_thinking(provider_id: str, actual_model: str) -> bool:
    if provider_id in ("deepseek", "cun"):
        return actual_model.startswith("deepseek-v4-pro")
    return False


def _max_tokens_for(actual_model: str, requested: int | None) -> int:
    limit = requested or 25000
    # DeepSeek 全系（v4-pro / flash / chat）都放开到 25k：批改 JSON 很长，
    # 8192 会被截断，表现就是「润色后全文只有一半」。
    if actual_model.startswith("deepseek") or actual_model.startswith("claude-"):
        return min(limit, 25000)
    if actual_model.startswith("mimo"):
        return min(limit, 6000)
    return min(limit, 8192)


def _supports_temperature(provider_id: str, actual_model: str) -> bool:
    """cun 上架的新模型（Claude 5 / GPT-6 等）已弃用 temperature。

    这类模型只要请求里带 temperature 就直接返回 400
    （`temperature` is deprecated for this model），因此中转站只给 DeepSeek 系发送。
    """
    if provider_id == "cun":
        return actual_model.startswith("deepseek")
    return True


def _openai_payload(
    actual_model: str,
    system_prompt: str,
    messages: list[dict],
    thinking: bool,
    max_tokens: int,
    temperature: float | None,
    json_mode: bool = False,
    provider_id: str = "",
) -> dict:
    full_messages: list[dict] = []
    if system_prompt:
        full_messages.append({"role": "system", "content": system_prompt})
    full_messages.extend(messages)
    payload: dict = {
        "model": actual_model,
        "messages": full_messages,
        "max_tokens": _max_tokens_for(actual_model, max_tokens),
    }
    if thinking:
        payload["thinking"] = {"type": "enabled"}
    elif temperature is not None and _supports_temperature(provider_id, actual_model):
        payload["temperature"] = temperature

    # DeepSeek 官方接口对 flash 等模型默认可能开启思考，显式声明关闭，
    # 否则推理文本会吃掉 max_tokens 导致正文为空。
    if provider_id == "deepseek":
        payload["thinking"] = {"type": "enabled" if thinking else "disabled"}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    return payload


def chat_text(
    provider: str,
    model: str,
    api_key: str,
    system_prompt: str = "",
    messages: list[dict] | None = None,
    base_url: str = "",
    thinking_enabled: bool = True,
    max_tokens: int | None = None,
    temperature: float = 0.3,
    json_mode: bool = False,
    timeout: tuple[int, int] | None = None,
) -> str:
    """统一文本对话接口，返回模型正文。

    provider 为 config.PROVIDERS 中的 id；local 需要 base_url。
    ``json_mode`` 要求模型只返回 JSON（OpenAI 兼容协议用 response_format，
    Gemini 用 responseMimeType）。
    ``timeout`` 为 (连接超时, 读取超时)，默认 (15, 300)；批改主流程会按剩余预算传入。
    """
    provider_id = str(provider or "").strip().lower()
    provider_config = get_provider(provider_id)
    if not provider_config:
        raise AIError(f"不支持的服务商：{provider}")

    actual_model = resolve_model(provider_id, model)
    if not actual_model:
        raise AIError("未指定模型")

    if provider_config.get("needs_base_url"):
        actual_base = str(base_url or provider_config.get("base_url") or "").rstrip("/")
        if not actual_base:
            raise AIError(f"{provider_config.get('name') or provider_id} 必须填写 Base URL")
    else:
        # 官方服务商固定用内置地址，忽略前端传来的 Base URL，避免把密钥发到别处
        actual_base = str(provider_config.get("base_url") or "").rstrip("/")

    messages = messages or []

    # ---- Gemini 原生协议 ----
    if provider_id == "gemini":
        url = f"{actual_base}/models/{actual_model}:generateContent"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["x-goog-api-key"] = api_key
        contents = []
        for message in messages:
            role = "model" if message.get("role") == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": str(message.get("content", ""))}]})
        payload: dict = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": _max_tokens_for(actual_model, max_tokens),
            },
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"
        data = _post_json(url, headers, payload, timeout=timeout or (15, 300))
        return _extract_gemini_content(data)

    # ---- OpenAI 兼容协议 ----
    thinking = bool(thinking_enabled) and _model_supports_thinking(provider_id, actual_model)
    payload = _openai_payload(
        actual_model, system_prompt, messages, thinking, max_tokens, temperature, json_mode,
        provider_id=provider_id,
    )
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if provider_id == "openrouter":
        headers.update(OPENROUTER_HEADERS)

    url = f"{actual_base}/chat/completions"
    logger.info(
        "AI 文本调用: provider=%s model=%s→%s thinking=%s",
        provider_id, model, actual_model, thinking,
    )
    try:
        data = _post_json(url, headers, payload, timeout=timeout or (15, 300))
    except AIError as exc:
        # 兜底：个别服务商对部分模型弃用 temperature，返回 400 时去掉后重试一次
        if (
            "temperature" not in payload
            or exc.status != 400
            or "temperature" not in (exc.details or "").lower()
        ):
            raise
        logger.warning("模型不接受 temperature 参数（%s），移除后重试一次", actual_model)
        payload.pop("temperature", None)
        data = _post_json(url, headers, payload, timeout=timeout or (15, 300))
    # json_mode 下推理文本不是答案，避免把 reasoning_content 当正文返回
    return _extract_openai_content(data, allow_reasoning_fallback=not json_mode)


# ---------------------------------------------------------------------------
# 图片预处理与视觉识别
# ---------------------------------------------------------------------------


def prepare_image_bytes(image_bytes: bytes, max_side: int = 3000, quality: int = 90) -> bytes:
    """用 Pillow 校正方向、转 RGB、限制边长并压缩为 JPEG。"""
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise AIError("图片超过 20MB，请压缩后重试")
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:  # pragma: no cover - 依赖缺失时给出明确提示
        raise AIError("缺少 Pillow 依赖，无法处理图片") from exc

    try:
        image = Image.open(io.BytesIO(image_bytes))
        image = ImageOps.exif_transpose(image)
        image = image.convert("RGB")
    except Exception as exc:  # noqa: BLE001
        raise AIError(f"无法读取图片：{exc}") from exc

    width, height = image.size
    longest = max(width, height)
    if longest > max_side:
        scale = max_side / float(longest)
        image = image.resize((max(1, int(width * scale)), max(1, int(height * scale))), Image.LANCZOS)

    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality, optimize=True)
    return buffer.getvalue()


def decode_data_url(data_url: str) -> bytes:
    """解析 data:image/...;base64,...；也接受纯 base64。"""
    text = str(data_url or "").strip()
    if not text:
        raise AIError("图片数据为空")
    match = re.match(r"^data:image/[a-zA-Z0-9.+-]+;base64,(.*)$", text, re.S)
    raw = match.group(1) if match else text
    try:
        return base64.b64decode(raw, validate=False)
    except Exception as exc:  # noqa: BLE001
        raise AIError(f"图片 base64 解码失败：{exc}") from exc


VISION_SYSTEM_PROMPT = """你是英语答题卡识别助手。你的任务是从答题卡照片中准确提取学生姓名、手写英语作文和书写情况。
只依据图片中真实可见的内容，不得补写、改写或虚构。"""


def build_vision_prompt(preset_name: str = "") -> str:
    name_hint = (
        f'已知姓名提示为“{preset_name}”，请优先核对并使用该姓名；若明显不符再按图片修正。'
        if preset_name
        else "请从答题卡顶部姓名栏读取学生姓名。"
    )
    return f"""这张图片是英语答题卡的扫描/拍照图。请完成以下任务并严格返回 JSON：

1. student_name：学生姓名。{name_hint}
2. essay_content：找到“学生作文区”的手写英文正文，逐行完整转写。
   - 保持原文拼写，不要自动纠正拼写错误（如 recieved 保持原样）。
   - 根据上下文主动补全单词间空格，使正文可读。
   - 忽略印刷体题干、横线、红色分数印章与批改痕迹。
   - 无法辨认的单词用 [?] 标记。
   - 自动修复明显的标点与空格疏漏（全角标点转半角），但绝不改写措辞。
3. uncertain_parts：无法辨认部位的简短说明，没有则为空字符串。
4. handwriting：按衡水体标准评估卷面，每项 0–10 整数分：
   slant（倾斜度：字母整体倾角是否统一、是否歪斜）、spacing（间隔：词间距与行间距是否均匀）、
   size（字体大小：大小是否一致、是否忽大忽小）、roundness（圆润度：字母是否饱满圆润、笔画是否到位）、
   corrections（卷面涂改：涂改、划痕、涂黑越少分越高）；
   另给 average（五项平均，保留一位小数）和 comment（一句评语，指出最需要改的一项）。
   如果作文区不是手写或图片不含书写信息，五项均填 0 且 comment 说明"无手写书写信息"。

只返回 JSON，不要 Markdown 代码块，不要额外解释：
{{"student_name": "...", "essay_content": "...", "uncertain_parts": "...", "handwriting": {{"slant": 0, "spacing": 0, "size": 0, "roundness": 0, "corrections": 0, "average": 0, "comment": "..."}}}}"""


def vision_extract(
    image_bytes: bytes,
    deepseek_api_key: str,
    preset_name: str = "",
    timeout: tuple[int, int] | None = None,
) -> dict:
    """用 DeepSeek 官方视觉模型识别答题卡。

    返回 dict：student_name / essay_content / uncertain_parts / handwriting。
    """
    if not deepseek_api_key:
        raise AIError("图片识别需要 DeepSeek API Key，请填写后重试")

    prepared = prepare_image_bytes(image_bytes)
    encoded = base64.b64encode(prepared).decode("ascii")
    prompt = build_vision_prompt(preset_name)

    payload = {
        "model": "deepseek-flash",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{encoded}",
                            "detail": "high",
                        },
                    },
                ],
            }
        ],
        "max_tokens": 8192,
        "thinking": {"type": "disabled"},
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {deepseek_api_key}",
    }
    logger.info("图片识别：DeepSeek Flash，图片 %d 字节", len(prepared))
    data = _post_json(
        "https://api.deepseek.com/v1/chat/completions",
        headers,
        payload,
        timeout=timeout or (15, 240),
    )
    content = _extract_openai_content(data)
    parsed = parse_json_object(content)
    if not isinstance(parsed, dict):
        raise AIError("图片识别返回格式异常")

    handwriting = parsed.get("handwriting")
    if not isinstance(handwriting, dict):
        handwriting = {}
    scores = []
    for key in HANDWRITING_KEYS:
        try:
            value = float(handwriting.get(key, 0) or 0)
        except (TypeError, ValueError):
            value = 0.0
        value = max(0.0, min(10.0, value))
        handwriting[key] = int(round(value))
        scores.append(handwriting[key])
    handwriting["average"] = round(sum(scores) / len(scores), 1) if scores else 0.0
    handwriting["comment"] = str(handwriting.get("comment") or "").strip()

    return {
        "student_name": str(parsed.get("student_name") or "").strip(),
        "essay_content": str(parsed.get("essay_content") or "").strip(),
        "uncertain_parts": str(parsed.get("uncertain_parts") or "").strip(),
        "handwriting": handwriting,
    }


# ---------------------------------------------------------------------------
# JSON 解析
# ---------------------------------------------------------------------------


def parse_json_object(text: str) -> dict:
    """从模型输出中提取第一个完整 JSON 对象。

    兼容 ```json 代码块、前后说明文字。解析失败时抛 AIError。
    """
    raw = str(text or "").strip()
    if not raw:
        raise AIError("模型返回为空，无法解析 JSON")
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```$", "", raw)
    start = raw.find("{")
    if start < 0:
        raise AIError("模型输出中找不到 JSON 对象", details=raw[:800])
    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(raw)):
        char = raw[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                candidate = raw[start:index + 1]
                try:
                    return json.loads(candidate)
                except json.JSONDecodeError as exc:
                    # 常见修复：去掉对象/数组结尾前的多余逗号
                    cleaned = re.sub(r",\s*([}\]])", r"\1", candidate)
                    try:
                        return json.loads(cleaned)
                    except json.JSONDecodeError:
                        raise AIError(
                            f"模型返回的 JSON 无法解析：{exc}", details=candidate[:800]
                        ) from exc
    raise AIError("模型返回的 JSON 不完整", details=raw[:800])

# ---------------------------------------------------------------------------
# DeepSeek 联网搜索（工具 API）
# ---------------------------------------------------------------------------

DEEPSEEK_SEARCH_URL = "https://api.deepseek.com/v1/tools/search"


def search_web(query: str, deepseek_api_key: str, count: int = 8, timeout=(10, 40)) -> list[dict]:
    """调用 DeepSeek 官方搜索接口，返回结构化网页结果。

    返回 ``[{title, url, summary, snippet, date, authority}]``；失败抛 AIError。
    该接口只走 DeepSeek 官方，与批改所用服务商无关。
    """
    if not deepseek_api_key:
        raise AIError("联网检索语料需要 DeepSeek API Key")
    query = (query or "").strip()
    if not query:
        raise AIError("检索关键词为空")
    payload = {
        "query": query[:128],
        "count": max(1, min(int(count or 8), 50)),
        "need_content": False,
    }
    data = _post_json(
        DEEPSEEK_SEARCH_URL,
        {
            "Authorization": f"Bearer {deepseek_api_key}",
            "Content-Type": "application/json",
        },
        payload,
        timeout=timeout,
    )
    results = []
    for item in data.get("results") or []:
        if not isinstance(item, dict):
            continue
        summary = (item.get("summary") or item.get("snippet") or "").strip()
        if not summary:
            continue
        results.append(
            {
                "title": (item.get("title") or "").strip(),
                "url": (item.get("url") or "").strip(),
                "summary": summary,
                "date": item.get("date") or "",
                "authority": item.get("authority"),
            }
        )
    return results
