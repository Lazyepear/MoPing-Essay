# -*- coding: utf-8 -*-
"""联网语料增强。

流程：用 DeepSeek 搜索接口按作文主题检索网页 → 把摘要交给 deepseek-flash 提炼
B2–C1 词块（排除高中课标词汇）→ 规范化并与模型自带语料合并。

设计目标：
- 语料至少 10 条，优先 12–18 条；
- 每条是 2–6 个词的词块，核心词为欧标 B2–C1，不用高中基础词充数；
- usage 是一句贴合本篇文章主题的完整英文例句；
- 检索失败时静默降级，不影响批改主流程。
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
from collections import OrderedDict

from . import ai_client, prompts

logger = logging.getLogger(__name__)

CORPUS_MIN = 10
CORPUS_MAX = 24
DEFAULT_SEARCH_MODEL = "deepseek-flash"

# 同一题目（同类型 + 同题目文本 + 同评分标准）复用同一套语料，
# 保证一个班的报告口径一致，也避免重复计费。
_CACHE_LIMIT = 20
_corpus_cache: "OrderedDict[str, list[dict]]" = OrderedDict()
# 批改可并发 8 路，缓存读写需要加锁
_cache_lock = threading.Lock()


def _cache_key(essay_type: str, prompt_text: str, rubric_name: str) -> str:
    raw = f"{essay_type}|{(prompt_text or '').strip()[:400]}|{rubric_name}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def get_cached_corpus(essay_type: str, prompt_text: str, rubric_name: str) -> list[dict] | None:
    key = _cache_key(essay_type, prompt_text, rubric_name)
    with _cache_lock:
        items = _corpus_cache.get(key)
        if items is not None:
            _corpus_cache.move_to_end(key)
        return items


def cache_corpus(essay_type: str, prompt_text: str, rubric_name: str, items: list[dict]) -> None:
    if not items:
        return
    key = _cache_key(essay_type, prompt_text, rubric_name)
    with _cache_lock:
        _corpus_cache[key] = items
        _corpus_cache.move_to_end(key)
        while len(_corpus_cache) > _CACHE_LIMIT:
            _corpus_cache.popitem(last=False)

_STOPWORDS = set(
    """the a an and or but if while when before after then than that this these those there here
    of to in on at for with from by as is are was were be been being it its they them their theirs
    he she his her him you your yours we our ours i my me mine not no nor so such very more most much
    many some any all both each either neither one two three can could may might must should would
    will shall do does did done have has had having just also into over under about across along
    through during between out up down off again further once only own same too s t don now""".split()
)

_ESSAY_TYPE_IN_ENGLISH = {
    "读后续写": "narrative continuation writing",
    "小作文": "practical writing",
}


def topic_keywords(*texts: str, limit: int = 6) -> list[str]:
    """从题目/作文里挑几个实词，作为搜索主题词。"""
    words = re.findall(r"[A-Za-z][A-Za-z'\-]{2,}", " ".join(t or "" for t in texts))
    freq: dict[str, int] = {}
    for word in words:
        lowered = word.lower()
        if lowered in _STOPWORDS or len(lowered) < 4:
            continue
        freq[lowered] = freq.get(lowered, 0) + 1
    ranked = sorted(freq.items(), key=lambda item: (-item[1], item[0]))
    picked: list[str] = []
    for word, _count in ranked:
        if any(word in other or other in word for other in picked):
            continue
        picked.append(word)
        if len(picked) >= limit:
            break
    return picked


def build_queries(*, essay_type: str = "", prompt_text: str = "", essay_text: str = "") -> list[str]:
    """构造 2 条检索语句：一条偏中文教研资源，一条偏英文语料库。"""
    keywords = topic_keywords(prompt_text, essay_text, limit=6)
    theme = " ".join(keywords[:5]).strip() or "perseverance competition"
    kind = _ESSAY_TYPE_IN_ENGLISH.get(essay_type, "English essay writing")
    if essay_type == "小作文":
        return [
            f"{theme} 英语 应用文 高级句型 词块 B2 C1",
            f"{kind} {theme} advanced collocations C1 formal expressions",
        ]
    return [
        f"{theme} 读后续写 高级词块 B2 C1 动作 心理 描写",
        f"{kind} {theme} advanced collocations C1 native expressions",
    ]


def _normalize_items(raw_items) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    for item in raw_items or []:
        if isinstance(item, str):
            expression, meaning, usage = item.strip(), "", ""
        elif isinstance(item, dict):
            expression = str(item.get("expression") or item.get("phrase") or "").strip()
            meaning = str(item.get("meaning") or item.get("definition") or "").strip()
            usage = str(item.get("usage") or item.get("example") or "").strip()
        else:
            continue
        if not expression or not usage:
            continue
        words = re.findall(r"[A-Za-z][A-Za-z'\-]*", expression)
        if not (1 <= len(words) <= 8):
            continue
        key = expression.lower()
        if key in seen:
            continue
        seen.add(key)
        items.append({"expression": expression, "meaning": meaning, "usage": usage})
        if len(items) >= CORPUS_MAX:
            break
    return items


def merge_corpus(primary: list[dict], secondary: list[dict]) -> list[dict]:
    """合并两份语料：primary 优先，按 expression 去重，最多 CORPUS_MAX 条。"""
    merged: list[dict] = []
    seen: set[str] = set()
    for item in list(primary or []) + list(secondary or []):
        expression = str(item.get("expression") or "").strip()
        if not expression:
            continue
        key = expression.lower()
        if key in seen:
            continue
        seen.add(key)
        merged.append(
            {
                "expression": expression,
                "meaning": str(item.get("meaning") or "").strip(),
                "usage": str(item.get("usage") or "").strip(),
            }
        )
        if len(merged) >= CORPUS_MAX:
            break
    return merged


def enrich_corpus(
    *,
    essay_text: str,
    prompt_text: str = "",
    essay_type: str = "",
    rubric_name: str = "",
    existing: list[dict] | None = None,
    deepseek_api_key: str,
    model: str = DEFAULT_SEARCH_MODEL,
    results_per_query: int = 8,
    timeout: tuple[int, int] | None = None,
) -> tuple[list[dict], dict]:
    """联网检索并提炼语料。

    返回 ``(items, meta)``；items 为空表示未取得可用语料（调用方保留原语料）。
    """
    if not deepseek_api_key:
        raise ai_client.AIError("联网检索语料需要 DeepSeek API Key")

    cached = get_cached_corpus(essay_type, prompt_text, rubric_name)
    if cached:
        return cached, {"queries": 0, "sources": 0, "model": model, "cached": True}

    queries = build_queries(essay_type=essay_type, prompt_text=prompt_text, essay_text=essay_text)
    sources: list[dict] = []
    seen_urls: set[str] = set()
    for query in queries:
        try:
            results = ai_client.search_web(
                query, deepseek_api_key, count=results_per_query, timeout=timeout or (10, 40)
            )
        except ai_client.AIError as exc:
            logger.warning("搜索失败（%s）：%s", query, exc)
            continue
        for item in results:
            url = item.get("url") or item.get("title") or ""
            if url and url in seen_urls:
                continue
            if url:
                seen_urls.add(url)
            sources.append(item)
        if len(sources) >= 14:
            break

    if not sources:
        raise ai_client.AIError("联网检索没有返回可用结果")

    system_prompt = prompts.build_corpus_system_prompt()
    user_prompt = prompts.build_corpus_user_prompt(
        essay_type=essay_type,
        rubric_name=rubric_name,
        essay_text=essay_text,
        prompt_text=prompt_text,
        sources=sources[:12],
        existing=[x for x in (existing or []) if isinstance(x, dict)][:8],
    )
    content = ai_client.chat_text(
        "deepseek",
        model,
        deepseek_api_key,
        system_prompt=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
        thinking_enabled=False,
        max_tokens=12000,
        temperature=0.6,
        json_mode=True,
        timeout=timeout,
    )
    data = ai_client.parse_json_object(content)
    raw_items = data.get("corpus") if isinstance(data, dict) else None
    items = _normalize_items(raw_items)
    if items:
        cache_corpus(essay_type, prompt_text, rubric_name, items)
    meta = {"queries": len(queries), "sources": len(sources), "model": model, "cached": False}
    return items, meta


def top_up_corpus(
    *,
    existing: list[dict],
    essay_text: str,
    prompt_text: str = "",
    essay_type: str = "",
    rubric_name: str = "",
    deepseek_api_key: str,
    model: str = DEFAULT_SEARCH_MODEL,
    need: int = 10,
    timeout: tuple[int, int] | None = None,
) -> list[dict]:
    """语料不足时再补一批（不走缓存，直接让模型补足差额）。"""
    if not deepseek_api_key:
        return []
    current = [x.get("expression", "") for x in existing if isinstance(x, dict)]
    deck = "、".join(current[:40]) or "（无）"
    system_prompt = prompts.build_corpus_system_prompt()
    user_prompt = (
        f"## 本次作文\n- 类型：{essay_type or '英语作文'}\n- 评分标准：{rubric_name or '高考'}\n\n"
        f"## 题目/前文\n{(prompt_text or '')[:600] or '（未提供）'}\n\n"
        f"## 学生作文\n{(essay_text or '')[:1400] or '（未提供）'}\n\n"
        f"## 已有语料（不要重复）\n{deck}\n\n"
        f"当前只有 {len(current)} 条，至少需要 {need} 条。请再补 {max(need - len(current), 6)} 条"
        "不重复的 B2–C1 词块，严格按 JSON 格式返回。"
    )
    try:
        content = ai_client.chat_text(
            "deepseek",
            model,
            deepseek_api_key,
            system_prompt=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
            thinking_enabled=False,
            max_tokens=12000,
            temperature=0.5,
            json_mode=True,
            timeout=timeout,
        )
        data = ai_client.parse_json_object(content)
        extra = _normalize_items(data.get("corpus") if isinstance(data, dict) else None)
        return extra
    except ai_client.AIError as exc:
        logger.warning("语料补足失败：%s", exc)
        return []
