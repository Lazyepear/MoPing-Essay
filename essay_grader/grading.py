# -*- coding: utf-8 -*-
"""批改编排：图片识别 → AI 批改 → 规范化 → Markdown/PDF → 摘要缓存。"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
import time
from collections import OrderedDict

from . import ai_client, corpus as corpus_module, pdf_gen, prompts, report as report_module, rubrics, train_loader
from .config import output_display_path
from .skill_prompts import resolve_level as resolve_skill_level
from .text_utils import (count_words, enforce_openings, name_from_filename,
                         parse_given_openings, student_key, truncate, word_target)

logger = logging.getLogger(__name__)


def _issue_headline(prompt_text: str) -> str:
    """取题目原文的第一句，作为订正单抬头的副标题（考试/题目名称）。"""
    text = (prompt_text or "").strip().replace("\n", " ")
    if not text:
        return ""
    return re.split(r"[。！？]", text)[0].strip()[:40]


def _class_from_name(student_name: str) -> str:
    """姓名里带班级时（如「许雅煊 208班」）拆出来填进信息栏。"""
    match = re.search(r"\d{1,3}\s*班|[A-Za-z]{1,4}\s*班", student_name or "")
    return match.group(0).replace(" ", "") if match else ""

def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except (TypeError, ValueError):
        return default


# 单篇批改的总时长预算（秒）。预算吃紧后跳过可选的增强步骤（篇幅压缩、联网语料），
# 核心步骤（识别、批改、报告、PDF）不受影响，前端不会无限等待。
# 提示词接入批改技能后单次调用明显变长，默认预算由 300 秒放宽到 600 秒，可用环境变量覆盖。
GRADE_TIME_BUDGET = _env_float("ESSAY_GRADE_BUDGET", 600.0)
# 主批改调用的 (连接超时, 读取超时)：长提示词 + 长 JSON 输出，读取超时同样放宽
GRADE_MAIN_TIMEOUT = (20, int(_env_float("ESSAY_GRADE_READ_TIMEOUT", 600.0)))
# 剩余预算低于该值时不再启动可选步骤
_OPTIONAL_STEP_MIN_SECONDS = 20.0


class GradeError(RuntimeError):
    """批改流程失败，附带已完成的处理步骤。"""

    def __init__(self, message: str, steps: list[dict] | None = None):
        super().__init__(message)
        self.steps = steps or []


# ---------------------------------------------------------------------------
# 教师学案摘要缓存
# ---------------------------------------------------------------------------

_summary_cache: "OrderedDict[str, dict]" = OrderedDict()
_cache_lock = threading.Lock()
_SUMMARY_CACHE_LIMIT = 300


def cache_summary(key: str, summary: dict) -> None:
    if not key:
        return
    with _cache_lock:
        _summary_cache[key] = summary
        _summary_cache.move_to_end(key)
        while len(_summary_cache) > _SUMMARY_CACHE_LIMIT:
            _summary_cache.popitem(last=False)


def summary_cache_key(
    student_key: str,
    *,
    student_name: str = "",
    essay_type: str = "",
    rubric: str = "",
    provider: str = "",
    model: str = "",
) -> str:
    """教师学案摘要的缓存键。

    同一篇作文换评分标准、服务商或模型重批后摘要会变，不能再命中旧摘要；
    教师端按同样的字段重算这个键来取摘要。
    """
    raw = "|".join(
        [
            str(student_key or ""),
            str(student_name or ""),
            str(essay_type or ""),
            str(rubric or ""),
            str(provider or "").strip().lower(),
            str(model or "").strip(),
        ]
    )
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:16]


def get_cached_summary(key: str) -> dict | None:
    if not key:
        return None
    with _cache_lock:
        summary = _summary_cache.get(key)
        if summary is not None:
            _summary_cache.move_to_end(key)
        return summary


# ---------------------------------------------------------------------------
# AI 调用与 JSON 重试
# ---------------------------------------------------------------------------


def _is_retryable(message: str) -> bool:
    """判断一次 AI 调用失败是否值得原样重试。

    只重试「内容侧」失败（空内容、截断、JSON 解析失败）；网络、超时、5xx
    可能已被上游计费，由 ai_client 决定是否重试，这里不再二次发送。
    """
    text = str(message or "")
    retryable_markers = ("内容为空", "截断", "JSON", "json")
    return any(marker in text for marker in retryable_markers)


def _call_grading_ai(
    *,
    provider: str,
    model: str,
    api_key: str,
    base_url: str,
    system_prompt: str,
    user_prompt: str,
    thinking_enabled: bool,
    timeout: tuple[int, int] | None = None,
) -> dict:
    def _once(thinking: bool) -> str:
        return ai_client.chat_text(
            provider=provider,
            model=model,
            api_key=api_key,
            system_prompt=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
            base_url=base_url,
            thinking_enabled=thinking,
            max_tokens=25000,
            temperature=0.25,
            json_mode=True,
            timeout=timeout,
        )

    try:
        content = _once(thinking_enabled)
    except ai_client.AIError as exc:
        message = str(exc)
        # 思考模式会占用输出预算，正文为空或被截断时关掉思考重试一次
        if thinking_enabled and ("内容为空" in message or "截断" in message):
            logger.warning("模型输出异常（%s），关闭思考模式重试一次", message[:80])
            content = _once(False)
        else:
            raise

    try:
        return ai_client.parse_json_object(content)
    except ai_client.AIError as first_error:
        logger.warning("批改 JSON 解析失败，尝试修复重试：%s", first_error)
        repair_messages = [
            {"role": "user", "content": user_prompt},
            {"role": "assistant", "content": content[:20000]},
            {
                "role": "user",
                "content": "上面的回复不是合法 JSON。请只输出一个完整、合法的 JSON 对象，"
                "不要任何解释、不要 Markdown 代码块、不要注释。字段与结构必须严格符合要求。",
            },
        ]
        repaired = ai_client.chat_text(
            provider=provider,
            model=model,
            api_key=api_key,
            system_prompt=system_prompt,
            messages=repair_messages,
            base_url=base_url,
            # 修复轮只做「把已有内容重排成合法 JSON」，不需要思考；若首轮已因截断失败，
            # 再开思考只会把输出预算再耗一遍
            thinking_enabled=False,
            max_tokens=25000,
            temperature=0.1,
            json_mode=True,
            timeout=timeout,
        )
        return ai_client.parse_json_object(repaired)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 篇幅压缩（考场词数控制）
# ---------------------------------------------------------------------------

_COMPRESS_SYSTEM = (
    "你是英语母语写作编辑。下面是一篇中国高中生的读后续写/应用文作文的润色稿，"
    "请把它压缩到 {low}–{high} 词（考场要求长度）：\n"
    "1) 每段开头语必须原样保留，一字不改；\n"
    "2) 保留情节顺序、人物、结局与主题，不要新增事件；\n"
    "3) 保留其中的高级词块与地道搭配；\n"
    "4) 删去重复表达、与主线无关的枝节、可合并的短句，优先合并同类动作与心理描写；\n"
    "5) 段落数量与原文一致；每段只保留 5–7 句，句子之间不要同义反复；\n"
    "6) 至少删掉原稿四分之一的句子：先删形容词堆叠、重复的心理描写、与主线无关的枝节，\n"
    "   再把两个短句合并成一句，最后才考虑压缩单句。\n"
    "只输出压缩后的英文正文，不要任何解释、标题、引号或 Markdown。"
)


def _compress_polished(
    *,
    text: str,
    provider: str,
    model: str,
    api_key: str,
    base_url: str,
    current_words: int,
    low: int,
    high: int,
    timeout: tuple[int, int] | None = None,
) -> str:
    over = max(0, current_words - high)
    system = _COMPRESS_SYSTEM.format(low=low, high=high) + (
        f"\n现在这篇稿子约 {current_words} 词，必须删到 {low}–{high} 词，绝不能超过 {high} 词；"
        f"至少还要删掉 {over} 个词。宁可删掉整段次要铺垫，也不要保留可有可无的句子。"
    )
    return ai_client.chat_text(
        provider=provider,
        model=model,
        api_key=api_key,
        system_prompt=system,
        messages=[{"role": "user", "content": text}],
        base_url=base_url,
        thinking_enabled=False,
        max_tokens=12000,
        temperature=0.15,
        timeout=timeout,
    )


def grade_essay(
    *,
    essay_type: str,
    rubric: str,
    student_name: str = "",
    essay_text: str = "",
    image: str = "",
    filename: str = "",
    scoring_enabled: bool = True,
    extra_prompt: str = "",
    provider: str = "deepseek",
    model: str = "deepseek-v4-pro",
    api_key: str = "",
    deepseek_api_key: str = "",
    base_url: str = "",
    thinking_enabled: bool = True,
    save_pdf: bool = True,
    web_corpus: bool = True,
    mode: str = "traditional",
    handwriting_strict: bool = True,
    word_count_eval: bool = False,
    skill_level: str = "",
) -> dict:
    """执行一次完整批改，返回前端约定的结果字典。

    失败时抛 :class:`GradeError`，其中 ``steps`` 为已完成的流水线步骤。
    """
    steps: list[dict] = []

    def add_step(name: str, result: str, status: str = "完成") -> None:
        steps.append({"name": name, "result": result, "status": status})

    started = time.monotonic()

    def remaining() -> float:
        return GRADE_TIME_BUDGET - (time.monotonic() - started)

    def budget_timeout(cap: int = 180) -> tuple[int, int]:
        """可选步骤的读取超时：不超过剩余预算，至少留 30 秒。

        必做步骤（识别、批改）不使用这个上限——预算吃紧时宁可跳过增强步骤，
        也不能把主批改调用掐死。
        """
        return (15, int(max(30.0, min(float(cap), remaining()))))

    try:
        essay_type = rubrics.normalize_essay_type(essay_type)
    except ValueError as exc:
        raise GradeError(str(exc), steps) from exc

    innovative = str(mode or "traditional").strip().lower() == "innovative"
    if innovative:
        if essay_type != "小作文":
            raise GradeError("创新模式仅适用于小作文；读后续写请使用常规批改", steps)
        # 创新模式自带高考压分红线，固定用高考常规评分标准并始终评分
        rubric = "gaokao"
        scoring_enabled = True

    try:
        rubric_config = rubrics.get_rubric_config(rubric, essay_type)
    except ValueError as exc:
        raise GradeError(str(exc), steps) from exc
    add_step(
        "评分标准",
        f"{rubric_config['name']} · 满分 {rubric_config['max_score']}",
    )

    # ---- 题目与备课资料 ----
    try:
        issue = train_loader.load_issue_info(essay_type)
        train_requirements, train_files = train_loader.load_train_requirements(essay_type)
    except Exception as exc:  # noqa: BLE001
        logger.warning("读取 Issue.txt 失败：%s", exc)
        issue = None
        train_requirements, train_files = "", []
    if issue and not issue.is_empty():
        extra_files = f"（另合并 {len(train_files)} 个补充文件）" if train_files else ""
        add_step("题目载入", f"{essay_type} Issue.txt{extra_files}")
    else:
        add_step("题目载入", "未找到 Issue.txt，将按作文内容判断", "跳过")

    # 词数目标以题目要求为准（如小作文 Issue.txt 写「130 词左右」）
    target_words, compress_low, compress_high = word_target(
        essay_type,
        issue.requirements if issue else "",
        issue.prompt_text if issue else "",
    )

    # ---- 图片识别 ----
    # 选择 DeepSeek 官方时，批改密钥本身即可用于答题卡识别。
    if not deepseek_api_key and str(provider).strip() == "deepseek":
        deepseek_api_key = api_key

    # 教师命名规则（分数_姓名_学号）比 OCR 更可靠，优先采用
    filename_name = name_from_filename(filename) if filename else ""

    handwriting = None
    if image:
        if not deepseek_api_key:
            raise GradeError("图片批改需要填写 DeepSeek API Key 用于识别答题卡", steps)
        try:
            image_bytes = ai_client.decode_data_url(image)
            try:
                vision = ai_client.vision_extract(
                    image_bytes,
                    deepseek_api_key,
                    preset_name=student_name or filename_name,
                )
            except ai_client.AIError as exc:
                # 只对「内容侧」错误重试一次：识别偶发返回截断/空 JSON。
                # 网络、超时、5xx 可能已计费，不在这里重试；密钥缺失、图片过大这类确定性错误重试也没有意义。
                if not _is_retryable(str(exc)):
                    raise
                logger.warning("图片识别失败（%s），重试一次", str(exc)[:80])
                vision = ai_client.vision_extract(
                    image_bytes,
                    deepseek_api_key,
                    preset_name=student_name or filename_name,
                )
        except ai_client.AIError as exc:
            add_step("图片识别", str(exc), "失败")
            raise GradeError(f"图片识别失败：{exc}", steps) from exc
        handwriting = vision.get("handwriting")
        essay_text = vision.get("essay_content") or ""
        if vision.get("student_name") and not filename_name:
            student_name = vision["student_name"]
        if not essay_text.strip():
            add_step("图片识别", "未识别到作文正文", "失败")
            raise GradeError("未能从图片中识别出作文正文，请更换更清晰的照片后重试", steps)
        uncertain = vision.get("uncertain_parts")
        if isinstance(uncertain, (list, tuple)):
            uncertain = "；".join(str(item).strip() for item in uncertain if str(item).strip())
        uncertain = str(uncertain or "").strip()
        step_result = f"识别正文 {count_words(essay_text)} 词"
        if uncertain:
            step_result += f" · 存疑：{truncate(uncertain, 80)}"
        add_step("图片识别", step_result)
    else:
        essay_text = (essay_text or "").strip()
        if not essay_text:
            raise GradeError("作文正文为空，请粘贴文本或上传答题卡图片", steps)
        add_step("文本输入", f"{count_words(essay_text)} 词")

    student_name = (student_name or "").strip()
    if not student_name and filename_name:
        student_name = filename_name
        add_step("姓名识别", f"来自文件名：{student_name}")
    student_name = student_name or "未命名学生"
    word_count = count_words(essay_text)
    key = student_key(essay_text)

    # ---- 组装提示词 ----
    if innovative:
        system_prompt = prompts.build_innovative_system_prompt(essay_type)
        user_prompt = prompts.build_innovative_user_prompt(
            student_name=student_name,
            essay_type=essay_type,
            essay_text=essay_text,
            word_count=word_count,
            prompt_text=issue.prompt_text if issue else "",
            requirements=issue.requirements if issue else "",
            given_openings=issue.given_openings if issue else "",
            train_requirements=train_requirements,
            extra_prompt=extra_prompt,
            handwriting=handwriting,
            handwriting_strict=handwriting_strict,
            word_count_eval=word_count_eval,
        )
    else:
        system_prompt = prompts.build_grade_system_prompt(
            rubric,
            essay_type,
            scoring_enabled=scoring_enabled,
            train_requirements=train_requirements,
            word_range=(target_words, compress_low, compress_high),
            skill_level=resolve_skill_level(provider, model, skill_level),
        )
        user_prompt = prompts.build_grade_user_prompt(
            student_name=student_name,
            essay_type=essay_type,
            essay_text=essay_text,
            word_count=word_count,
            prompt_text=issue.prompt_text if issue else "",
            requirements=issue.requirements if issue else "",
            given_openings=issue.given_openings if issue else "",
            extra_prompt=extra_prompt,
            handwriting=handwriting,
            scoring_enabled=scoring_enabled,
            rubric_id=rubric,
            word_range=(target_words, compress_low, compress_high),
        )

    # ---- AI 批改 ----
    try:
        raw_report = _call_grading_ai(
            provider=provider,
            model=model,
            api_key=api_key,
            base_url=base_url,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            thinking_enabled=thinking_enabled,
            timeout=GRADE_MAIN_TIMEOUT,
        )
    except ai_client.AIError as exc:
        add_step("AI 批改", str(exc), "失败")
        raise GradeError(f"AI 批改失败：{exc}", steps) from exc

    if innovative:
        report = report_module.normalize_innovative(
            raw_report,
            rubric_config,
            essay_type=essay_type,
            handwriting=handwriting,
            handwriting_strict=handwriting_strict,
        )
        if report_module.sheet_is_empty(report["sheet"]):
            add_step("AI 批改", "模型未返回订正单正文", "失败")
            raise GradeError("模型未返回订正单正文，请重试", steps)
        # 抬头副标题（题目名称）与班级：只有创新模式的订正单需要
        report["sheet"]["exam_title"] = _issue_headline(issue.prompt_text if issue else "")
        report["sheet"]["class_name"] = _class_from_name(student_name)
    else:
        report = report_module.normalize_report(raw_report, rubric_config, scoring_enabled, handwriting=handwriting)
    add_step(
        "AI 批改",
        (
            f"{provider} · {model} · {report['total_score']}/{report['max_score']} "
            f"· {report['band']}"
            if report["total_score"] is not None
            else f"{provider} · {model} · 未评分"
        ),
    )

    openings = parse_given_openings(issue.given_openings if issue else "")
    if openings and not innovative:
        report["polished_essay"] = enforce_openings(report.get("polished_essay") or "", openings)

    # ---- 篇幅压缩：润色稿超过考场长度时再压一次（最多两轮） ----
    polished = report.get("polished_essay") or ""
    polished_words = count_words(polished)
    limit = compress_high + 25
    floor = int(round(target_words * 0.8))
    target_high = compress_high + 5
    if polished and polished_words > limit and remaining() < _OPTIONAL_STEP_MIN_SECONDS:
        add_step("篇幅压缩", "总时长预算不足，保留原文", "跳过")
    elif polished and polished_words > limit:
        current_text, current_words = polished, polished_words
        done = False
        budget_stopped = False
        for _ in range(2):
            if remaining() < _OPTIONAL_STEP_MIN_SECONDS:
                budget_stopped = True
                break
            try:
                shortened = _compress_polished(
                    text=current_text,
                    provider=provider,
                    model=model,
                    api_key=api_key,
                    base_url=base_url,
                    current_words=current_words,
                    low=compress_low,
                    high=compress_high,
                    timeout=budget_timeout(180),
                ).strip()
            except ai_client.AIError as exc:
                add_step("篇幅压缩", f"压缩失败：{str(exc)[:60]}", "跳过")
                break
            shortened_words = count_words(shortened)
            if not shortened_words or shortened_words >= current_words:
                break
            current_text, current_words = shortened, shortened_words
            if shortened_words <= target_high:
                done = True
                break
            if shortened_words < floor:
                # 已经压过头、结果不可用（会保留原文），没必要再花一次调用
                break
        if current_words < polished_words and current_words >= floor:
            final_text = enforce_openings(current_text, openings) if openings else current_text
            report["polished_essay"] = final_text
            add_step("篇幅压缩", f"{polished_words} → {current_words} 词" + ("" if done else "（仍偏长）"))
        elif budget_stopped and current_words >= polished_words:
            add_step("篇幅压缩", "总时长预算不足，保留原文", "跳过")
        else:
            add_step("篇幅压缩", f"压缩结果异常（{current_words} 词），保留原文", "跳过")

    # ---- 联网补充语料（DeepSeek 搜索 + flash 提炼 B2–C1 词块） ----
    if innovative:
        add_step("语料检索", "创新模式由模型直接给语料锦囊，不联网补充", "跳过")
    elif web_corpus and deepseek_api_key and remaining() < _OPTIONAL_STEP_MIN_SECONDS:
        add_step("语料检索", "总时长预算不足，保留模型语料", "跳过")
    elif web_corpus and deepseek_api_key:
        try:
            items, meta = corpus_module.enrich_corpus(
                essay_text=essay_text,
                prompt_text=issue.prompt_text if issue else "",
                essay_type=essay_type,
                rubric_name=rubric_config["name"],
                existing=report.get("corpus") or [],
                deepseek_api_key=deepseek_api_key,
                timeout=budget_timeout(120),
            )
            if items:
                merged = corpus_module.merge_corpus(items, report.get("corpus") or [])
                if len(merged) < corpus_module.CORPUS_MIN:
                    extra = corpus_module.top_up_corpus(
                        existing=merged,
                        essay_text=essay_text,
                        prompt_text=issue.prompt_text if issue else "",
                        essay_type=essay_type,
                        rubric_name=rubric_config.get("name", ""),
                        deepseek_api_key=deepseek_api_key,
                        need=corpus_module.CORPUS_MIN,
                        timeout=budget_timeout(120),
                    )
                    merged = corpus_module.merge_corpus(merged, extra)
                report["corpus"] = merged
                source_note = "复用同题语料" if meta.get("cached") else f"联网检索 {meta['sources']} 篇网页"
                add_step(
                    "语料检索",
                    f"{source_note} · 语料 {len(report['corpus'])} 条",
                )
            else:
                add_step("语料检索", "未取得新语料，保留模型语料", "跳过")
        except ai_client.AIError as exc:
            add_step("语料检索", f"联网补充失败：{str(exc)[:60]}", "跳过")
    else:
        add_step("语料检索", "未提供 DeepSeek Key，保留模型语料", "跳过")

    markdown = report_module.render_markdown(
        report,
        student_name=student_name,
        essay_type=essay_type,
        rubric_config=rubric_config,
        word_count=word_count,
        handwriting=handwriting,
        essay_text=essay_text,
    )
    add_step("报告生成", f"Markdown {len(markdown)} 字")

    summary = report_module.summarize_for_teacher(report, student_name)
    cache_summary(
        summary_cache_key(
            key,
            student_name=student_name,
            essay_type=essay_type,
            rubric=rubric_config["id"],
            provider=provider,
            model=model,
        ),
        summary,
    )

    # ---- PDF ----
    pdf_path = ""
    pdf_error = ""
    if save_pdf:
        try:
            _, pdf_path = pdf_gen.save_report_pdf(
                markdown,
                student_name,
                essay_type,
                rubric_name=rubric_config["name"],
                innovative=innovative,
                sheet=report.get("sheet") if innovative else None,
            )
            add_step("PDF 保存", output_display_path(pdf_path))
        except pdf_gen.PDFError as exc:
            pdf_error = str(exc)
            add_step("PDF 保存", pdf_error, "失败")
    else:
        add_step("PDF 保存", "本次未要求保存 PDF", "跳过")

    return {
        "success": True,
        "student_name": student_name,
        "essay_type": essay_type,
        "mode": "innovative" if innovative else "traditional",
        "rubric": {
            "id": rubric_config["id"],
            "name": rubric_config["name"],
            "max_score": rubric_config["max_score"],
        },
        "report": report,
        "grading_markdown": markdown,
        "word_count": word_count,
        "handwriting": handwriting,
        "essay_text": essay_text,
        "student_key": key,
        "pdf_path": pdf_path,
        "pdf_error": pdf_error,
        "pipeline_steps": steps,
    }
