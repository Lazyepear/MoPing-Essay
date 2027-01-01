# -*- coding: utf-8 -*-
"""教师学案生成。"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import Counter, OrderedDict

from . import ai_client, grading, pdf_gen, prompts, train_loader, report as report_module, rubrics
from .config import (COMPACT_HANDOUT_ABOVE, HANDWRITING_KEYS, HANDWRITING_LABELS,
                     HANDWRITING_PENALTY_THRESHOLD, MAX_HANDOUT_STUDENTS,
                     TEACHER_CACHE_LIMIT)
from .text_utils import count_words, truncate

logger = logging.getLogger(__name__)

# 教师学案的总时长预算（秒）。缺摘要的学生要逐份串行补生成，
# 预算吃紧后不再继续补，避免几十份作文把一次请求拖到超时。
HANDOUT_TIME_BUDGET = 600.0
_OPTIONAL_STEP_MIN_SECONDS = 20.0

_teacher_cache: "OrderedDict[str, dict]" = OrderedDict()
_teacher_lock = threading.Lock()


class HandoutError(RuntimeError):
    pass


def _student_identity(student: dict) -> str:
    """学案缓存用的学生标识。

    优先用批改时返回的 ``student_key``；前端没带（例如只粘贴了文本）时用
    「姓名 + 原文」哈希兜底——否则多个学生都记成空串，两批不同的学生会命中同一份学案。
    """
    key = str(student.get("student_key") or "").strip()
    if key:
        return key
    name = str(student.get("student_name") or "").strip()
    essay = str(student.get("essay_text") or "").strip()
    return "n:" + hashlib.md5(f"{name}|{essay}".encode("utf-8")).hexdigest()[:12]


def _cache_key(
    essay_type: str,
    rubric: str,
    student_keys: list[str],
    provider: str,
    model: str,
    thinking_enabled: bool = True,
    issue_digest: str = "",
    student_names: list[str] | None = None,
) -> str:
    # 带上服务商与模型：换模型重新生成时不能命中旧模型的学案（学案里会写明批改模型）；
    # 带上 Issue.txt 摘要与学生姓名：改了题目或改了姓名后重新生成，不能拿旧学案糊弄。
    raw = "|".join(
        [
            essay_type, rubric, provider, model,
            "think" if thinking_enabled else "nothink",
            str(issue_digest or ""),
            "~".join(student_names or []),
            *student_keys,
        ]
    )
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:16]


def _cache_get(key: str) -> dict | None:
    with _teacher_lock:
        value = _teacher_cache.get(key)
        if value is not None:
            _teacher_cache.move_to_end(key)
        return value


def _cache_put(key: str, value: dict) -> None:
    with _teacher_lock:
        _teacher_cache[key] = value
        _teacher_cache.move_to_end(key)
        while len(_teacher_cache) > TEACHER_CACHE_LIMIT:
            _teacher_cache.popitem(last=False)


_FALLBACK_SUMMARY_PROMPT = """请快速诊断下面这篇学生英语作文，只返回一个 JSON 对象：
{"band": "第四档", "errors": [{"type": "grammar", "original": "原文中连续的错误片段",
  "corrected": "修改后的片段", "explanation": "一句话说明"}], "teacher_note": "一句话学情备注"}
要求：type 只能是 grammar / spelling / vocabulary / punctuation / chinglish / coherence / content；
original 必须是原文里真实存在的连续片段；errors 按实际错误给 3-8 条；不要输出总分、维度分或书写五项。
不要输出任何解释性文字。"""


def _fallback_summary(
    *,
    student_name: str,
    essay_text: str,
    essay_type: str,
    rubric_config: dict,
    provider: str,
    model: str,
    api_key: str,
    base_url: str,
    thinking_enabled: bool,
    timeout: tuple[int, int] | None = None,
) -> dict:
    system_prompt = (
        "你是英语写作测评助手，只输出 JSON。\n\n"
        + rubrics.build_rubric_prompt(rubric_config["id"], essay_type, True)
    )
    user_prompt = (
        f"{_FALLBACK_SUMMARY_PROMPT}\n\n"
        f"满分：{rubric_config['max_score']}\n"
        f"学生：{student_name}\n"
        f"词数：{count_words(essay_text)}\n\n"
        "作文原文：\n<<<ESSAY\n"
        + essay_text.strip()[:6000]
        + "\nESSAY>>>"
    )
    try:
        content = ai_client.chat_text(
            provider=provider,
            model=model,
            api_key=api_key,
            system_prompt=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
            base_url=base_url,
            # 尊重调用方的思考开关：思考会占用输出预算，用户关掉后这里不应再强行打开
            thinking_enabled=thinking_enabled,
            max_tokens=12000,
            temperature=0.1,
            json_mode=True,
            timeout=timeout,
        )
        try:
            raw = ai_client.parse_json_object(content)
        except ai_client.AIError:
            # 兜底：从最后一个 { 起尝试解析，仍失败则抛出原错误
            start = content.rfind("{")
            if start < 0:
                raise
            raw = json.loads(content[start:])
        if not isinstance(raw, dict):
            raise ValueError("摘要不是 JSON 对象")
    except Exception as exc:  # noqa: BLE001
        logger.warning("学生摘要生成失败（%s）：%s", student_name, exc)
        return {
            "student_name": student_name,
            "total_score": None,
            "max_score": rubric_config["max_score"],
            "band": "未评分",
            "content_score": None,
            "handwriting_adjustment": None,
            "handwriting_average": None,
            "handwriting": {},
            "plot_judgement": "",
            "pacing_note": "",
            "errors": [],
            "teacher_note": "（本次未能生成摘要，建议在学案中人工补充该生情况。）",
        }

    errors = []
    for item in raw.get("errors") or []:
        normalized = report_module.normalize_error(item)
        if not normalized or not (normalized.get("original") or "").strip():
            continue
        errors.append(
            {
                "type": normalized["type"],
                "type_label": normalized["type_label"],
                "original": truncate(normalized["original"], 200),
                "corrected": truncate(normalized["corrected"], 200),
                "explanation": truncate(normalized["explanation"], 200),
            }
        )

    return {
        "student_name": student_name,
        "total_score": None,
        "max_score": rubric_config["max_score"],
        "band": str(raw.get("band") or "未评分"),
        "content_score": None,
        "handwriting_adjustment": None,
        "handwriting_average": None,
        "handwriting": {},
        "plot_judgement": "",
        "pacing_note": "",
        "errors": errors[:20],
        "teacher_note": str(raw.get("teacher_note") or ""),
    }


def _summary_text_for(summary: dict, compact: bool = False) -> str:
    """学案提示词里的单个学生记录。

    大班（超过 ``COMPACT_HANDOUT_ABOVE`` 人）时压缩为「分数 + 书写 + 前 4 条错误 + 一句备注」，
    避免几十份带解释的错误清单把提示词撑爆；小班保持完整记录。
    """
    if not compact:
        return report_module.summary_to_text(summary)
    lines = [
        f"### {summary.get('student_name') or '学生'}",
        f"- 得分：{summary.get('total_score')}/{summary.get('max_score')}（{summary.get('band')}）",
    ]
    adjustment = summary.get("handwriting_adjustment")
    if adjustment:
        lines.append(f"- 书写加减分：{adjustment:+d}")
    errors = summary.get("errors") or []
    if errors:
        pieces = []
        for error in errors[:4]:
            label = error.get("type_label") or error.get("type") or "其他"
            original = truncate((error.get("original") or "").strip(), 60)
            corrected = truncate((error.get("corrected") or "").strip(), 60)
            piece = f"[{label}] {original}"
            if corrected:
                piece += f" → {corrected}"
            pieces.append(piece)
        lines.append("- 错误记录：" + "；".join(pieces))
    note = str(summary.get("teacher_note") or "").strip()
    if note:
        lines.append(f"- 教师备注：{truncate(note, 60)}")
    return "\n".join(lines)


def _build_stats(summaries: list[dict]) -> dict:
    """统计学案需要的三类信号：拼写错≥3、衔接不当、卷面低于扣分线。"""
    spelling: list[dict] = []
    cohesion: list[str] = []
    low_handwriting: list[dict] = []
    for summary in summaries:
        name = summary.get("student_name") or "学生"
        errors = summary.get("errors") or []
        spelling_pairs = [
            (str(item.get("wrong") or "").strip(), str(item.get("right") or "").strip())
            for item in (summary.get("spelling_errors") or [])
            if str(item.get("wrong") or "").strip()
        ]
        if not spelling_pairs:
            for error in errors:
                if error.get("type") != "spelling":
                    continue
                wrong = (error.get("original") or "").strip()
                right = (error.get("corrected") or "").strip()
                if wrong:
                    spelling_pairs.append((wrong, right))
        if len(spelling_pairs) >= 3:
            spelling.append({"name": name, "pairs": spelling_pairs[:8]})
        if any(error.get("type") == "coherence" for error in errors):
            cohesion.append(name)
        average = summary.get("handwriting_average")
        if isinstance(average, (int, float)) and 0 < float(average) < HANDWRITING_PENALTY_THRESHOLD:
            low_handwriting.append({"name": name, "average": round(float(average), 1)})
    return {
        "spelling": spelling,
        "cohesion": cohesion,
        "low_handwriting": low_handwriting,
    }


def _build_class_overview(summaries: list[dict]) -> dict:
    """班级整体情况：老师最先要看的那些数字，全部由后端算好，模型只负责排版。"""
    total = len(summaries)
    scored = [
        summary for summary in summaries
        if isinstance(summary.get("total_score"), (int, float))
    ]
    scores = [float(item["total_score"]) for item in scored]
    max_score = max(
        (int(item.get("max_score") or 0) for item in summaries),
        default=0,
    )

    bands = Counter(str(item.get("band") or "未评分") for item in summaries)
    band_rows = [
        {"name": name, "count": count, "ratio": round(count / total, 3) if total else 0}
        for name, count in bands.most_common()
    ]

    # 卷面五维班级平均
    handwriting_items = [
        item for item in summaries
        if isinstance(item.get("handwriting_average"), (int, float)) and float(item["handwriting_average"]) > 0
    ]
    dims: dict[str, float] = {}
    for key in HANDWRITING_KEYS:
        values = []
        for item in handwriting_items:
            raw = (item.get("handwriting") or {}).get(key)
            if isinstance(raw, (int, float)):
                values.append(float(raw))
        if values:
            dims[HANDWRITING_LABELS.get(key, key)] = round(sum(values) / len(values), 1)
    handwriting_average = (
        round(sum(float(item["handwriting_average"]) for item in handwriting_items) / len(handwriting_items), 1)
        if handwriting_items else 0.0
    )
    weakest = min(dims.items(), key=lambda pair: pair[1])[0] if dims else ""

    # 高频错因 Top3
    error_counter: Counter = Counter()
    examples: dict[str, dict] = {}
    for item in summaries:
        name = item.get("student_name") or "学生"
        for error in item.get("errors") or []:
            label = str(error.get("type_label") or error.get("type") or "其他").strip() or "其他"
            error_counter[label] += 1
            if label not in examples and str(error.get("original") or "").strip():
                examples[label] = {"name": name, "original": str(error.get("original")).strip()}
    top_errors = [
        {
            "label": label,
            "count": count,
            "ratio": round(count / total, 3) if total else 0,
            "example": examples.get(label, {}),
        }
        for label, count in error_counter.most_common(3)
    ]

    # 读后续写：情节与节奏
    plot_doubtful: list[str] = []
    plot_off_theme: list[str] = []
    pacing: list[str] = []
    for item in summaries:
        name = item.get("student_name") or "学生"
        judgement = str(item.get("plot_judgement") or "")
        if "存疑" in judgement:
            plot_doubtful.append(name)
        if "偏离" in judgement:
            plot_off_theme.append(name)
        if str(item.get("pacing_note") or "").strip():
            pacing.append(name)

    # 重点关注名单
    focus: list[dict] = []
    for item in summaries:
        name = item.get("student_name") or "学生"
        reasons = []
        score = item.get("total_score")
        if isinstance(score, (int, float)) and max_score and float(score) < max_score * 0.6:
            reasons.append(f"低分 {score}/{max_score}")
        adjustment = item.get("handwriting_adjustment")
        if isinstance(adjustment, (int, float)) and adjustment < 0:
            reasons.append("卷面扣分")
        if len(item.get("spelling_errors") or []) >= 3:
            reasons.append("拼写错误 ≥3 个")
        if reasons:
            focus.append({"name": name, "reason": "、".join(reasons)})

    return {
        "count": total,
        "scored_count": len(scored),
        "max_score": max_score,
        "average": round(sum(scores) / len(scores), 1) if scores else None,
        "highest": max(scores) if scores else None,
        "lowest": min(scores) if scores else None,
        "bands": band_rows,
        "handwriting": {
            "count": len(handwriting_items),
            "average": handwriting_average,
            "dims": dims,
            "weakest": weakest,
        },
        "top_errors": top_errors,
        "plot": {
            "doubtful": plot_doubtful,
            "off_theme": plot_off_theme,
            "pacing": pacing,
        },
        "focus": focus,
    }


def _call_teacher_ai(
    *,
    provider: str,
    model: str,
    api_key: str,
    base_url: str,
    user_prompt: str,
    thinking_enabled: bool,
    timeout: tuple[int, int] | None = None,
) -> str:
    """调用模型生成学案正文；正文为空或被截断时关掉思考重试一次。"""

    def _once(thinking: bool) -> str:
        return ai_client.chat_text(
            provider=provider,
            model=model,
            api_key=api_key,
            system_prompt=prompts.TEACHER_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
            base_url=base_url,
            thinking_enabled=thinking,
            max_tokens=25000,
            temperature=0.4,
            timeout=timeout,
        )

    try:
        return _once(thinking_enabled)
    except ai_client.AIError as exc:
        message = str(exc)
        # 思考过程会挤占输出预算，学案正文被截断或为空时关掉思考重试一次
        if thinking_enabled and ("内容为空" in message or "截断" in message):
            logger.warning("教师学案输出异常（%s），关闭思考模式重试一次", message[:80])
            return _once(False)
        raise


def _strip_code_fence(markdown: str) -> str:
    """模型偶尔会用 ```markdown 包住整篇学案，这里只去掉首尾这一对围栏。"""
    if not markdown.startswith("```"):
        return markdown
    lines = markdown.split("\n", 1)
    body = lines[1] if len(lines) > 1 else ""
    if body.rstrip().endswith("```"):
        body = body.rstrip()[:-3]
    return body.strip()


def generate_handout(
    *,
    students: list[dict],
    essay_type: str,
    rubric: str,
    provider: str,
    model: str,
    api_key: str,
    base_url: str = "",
    thinking_enabled: bool = True,
    save_pdf: bool = True,
) -> dict:
    """根据一组学生批改摘要生成班级教师学案。"""
    try:
        essay_type = rubrics.normalize_essay_type(essay_type)
    except ValueError as exc:
        raise HandoutError(str(exc)) from exc

    try:
        rubric_config = rubrics.get_rubric_config(rubric, essay_type)
    except ValueError as exc:
        raise HandoutError(str(exc)) from exc

    if not students:
        raise HandoutError("没有可用于生成学案的作文，请先完成批改")
    if len(students) > MAX_HANDOUT_STUDENTS:
        raise HandoutError(
            f"一次最多生成 {MAX_HANDOUT_STUDENTS} 份作文的学案（当前 {len(students)} 份），请分批处理"
        )

    keys = [_student_identity(student) for student in students]
    names = [str(student.get("student_name") or "").strip() for student in students]
    # Issue.txt 参与缓存键：题目内容变了，学案里引用的题目/写作要求也必须跟着更新
    issue_raw, _ = train_loader.read_issue_text(essay_type)
    issue_digest = hashlib.md5(issue_raw.encode("utf-8")).hexdigest()[:12] if issue_raw else ""
    cache_key = _cache_key(
        essay_type, rubric, keys, provider, model, thinking_enabled,
        issue_digest=issue_digest, student_names=names,
    )
    cached = _cache_get(cache_key)
    if cached:
        result = dict(cached)
        result["cached"] = True
        return result

    issue = train_loader.load_issue_info(essay_type)
    grading_points = "\n".join(
        part for part in [issue.scoring_criteria.strip(), issue.grading_dimensions.strip()] if part
    )

    started = time.monotonic()

    def remaining() -> float:
        return HANDOUT_TIME_BUDGET - (time.monotonic() - started)

    def budget_timeout(cap: int = 180) -> tuple[int, int]:
        """按剩余预算收紧读取超时，至少留 30 秒。"""
        return (15, int(max(30.0, min(float(cap), remaining()))))

    reused = 0
    compact_summaries = len(students) > COMPACT_HANDOUT_ABOVE
    summary_lines: list[str] = []
    summaries: list[dict] = []
    for index, student in enumerate(students, start=1):
        name = str(student.get("student_name") or f"学生{index}").strip()
        key = str(student.get("student_key") or "").strip()
        summary = None
        if key:
            summary = grading.get_cached_summary(
                grading.summary_cache_key(
                    key,
                    student_name=name,
                    essay_type=essay_type,
                    rubric=rubric_config["id"],
                    provider=provider,
                    model=model,
                )
            )
        if summary:
            reused += 1
        else:
            essay_text = str(student.get("essay_text") or "").strip()
            note = "（缺少原文与摘要，建议人工补充。）"
            if essay_text and remaining() < _OPTIONAL_STEP_MIN_SECONDS:
                note = "（总时长预算不足，本次未生成摘要，建议人工补充。）"
            elif essay_text:
                summary = _fallback_summary(
                    student_name=name,
                    essay_text=essay_text,
                    essay_type=essay_type,
                    rubric_config=rubric_config,
                    provider=provider,
                    model=model,
                    api_key=api_key,
                    base_url=base_url,
                    thinking_enabled=thinking_enabled,
                    timeout=budget_timeout(120),
                )
            summary = summary or {
                "student_name": name,
                "total_score": None,
                "max_score": rubric_config["max_score"],
                "band": "未评分",
                "content_score": None,
                "handwriting_adjustment": None,
                "handwriting_average": None,
                "handwriting": {},
                "plot_judgement": "",
                "pacing_note": "",
                "errors": [],
                "teacher_note": note,
            }
        summaries.append(summary)
        summary_lines.append(_summary_text_for(summary, compact=compact_summaries))

    stats = _build_stats(summaries)
    overview = _build_class_overview(summaries)
    user_prompt = prompts.build_teacher_user_prompt(
        essay_type=essay_type,
        rubric_name=rubric_config["name"],
        model_name=f"{provider} · {model}",
        max_score=int(rubric_config["max_score"]),
        score_hint=str(rubric_config.get("score_hint") or ""),
        prompt_text=issue.prompt_text,
        requirements=issue.requirements,
        given_openings=issue.given_openings,
        grading_points=grading_points,
        students=summaries,
        stats=stats,
        class_overview=overview,
        summary_lines=summary_lines,
    )

    try:
        markdown = _call_teacher_ai(
            provider=provider,
            model=model,
            api_key=api_key,
            base_url=base_url,
            user_prompt=user_prompt,
            thinking_enabled=thinking_enabled,
            timeout=budget_timeout(300),
        )
    except ai_client.AIError as exc:
        raise HandoutError(f"教师学案生成失败：{exc}") from exc

    markdown = _strip_code_fence(markdown.strip())
    if not markdown:
        raise HandoutError("AI 未返回教师学案内容，请重试")

    pdf_path = ""
    pdf_error = ""
    if save_pdf:
        try:
            _, pdf_path = pdf_gen.save_teacher_pdf(
                markdown,
                essay_type,
                banner={
                    "title": "班级教师学案",
                    "subtitle": "英语作文 AI 智能批改 · Teacher Handout",
                    "title_subtitle": "课堂讲评用",
                    "meta_items": [
                        ("类型", essay_type),
                        ("评分标准", rubric_config["name"]),
                        ("份数", f"共 {len(students)} 份"),
                        ("日期", pdf_gen.today_str()),
                    ],
                },
            )
        except pdf_gen.PDFError as exc:
            pdf_error = str(exc)

    result = {
        "success": True,
        "teacher_markdown": markdown,
        "student_count": len(students),
        "rubric": {"id": rubric_config["id"], "name": rubric_config["name"]},
        "cached": False,
        "reused_summaries": reused,
        "pdf_path": pdf_path,
        "pdf_error": pdf_error,
    }
    _cache_put(cache_key, result)
    return result
