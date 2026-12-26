# -*- coding: utf-8 -*-
"""批改结果规范化与 Markdown 报告渲染。

报告结构沿用原有设计：
整体评价（含书写得分与评语）→ 评分表（只有“作文内容得分”“书写加分/扣分”两行）
→ 具体错误清单 → 逐句精修 → 润色后全文 → 语料积累（分条词块，不用表格）。
后端负责分数校验与总分计算，前端与 PDF 看到的报告始终一致。
"""
from __future__ import annotations

import re
from functools import lru_cache

from .config import (HANDWRITING_KEYS, HANDWRITING_LABELS,
                     handwriting_adjustment_for)
from .prompts import ERROR_TYPES
from .text_utils import truncate

# 润色全文 / 逐句精修会按语料表反复构造同一条正则，这里统一缓存编译结果
_BOLD_SPLIT_RE = re.compile(r"(\*\*.+?\*\*)")
_GLOSS_RE = re.compile(r"（([^（）]{1,60})）")


@lru_cache(maxsize=1024)
def _compile(pattern: str, flags: int = 0):
    """带缓存的 re.compile：同一批词块在多段文本里会重复用到。"""
    return re.compile(pattern, flags)

# 模型可自由填写中英文类型名，这里按关键词归一到 7 个标准类型（顺序即优先级）
_ERROR_TYPE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("spelling", ("拼写", "错词", "单词拼写", "大小写", "capitalization", "spelling", "typo")),
    ("chinglish", ("中式", "母语", "chinglish")),
    ("coherence", ("衔接", "连贯", "过渡", "cohesion", "coherence")),
    ("punctuation", ("标点", "punctuation")),
    ("vocabulary", ("词汇", "用词", "搭配", "选词", "vocabulary", "collocation", "word choice", "word_choice")),
    ("content", ("内容", "偏题", "切题", "立意", "主题", "content", "logic", "逻辑")),
    ("grammar", (
        "语法", "时态", "语态", "主谓", "一致", "单复数", "冠词", "从句", "非谓语",
        "句式", "句法", "grammar", "tense", "sentence_structure",
    )),
)

ERROR_TYPE_LABELS = {
    "grammar": "语法",
    "spelling": "拼写",
    "vocabulary": "词汇",
    "punctuation": "标点",
    "chinglish": "中式表达",
    "coherence": "衔接连贯",
    "content": "内容切题",
}


def canonical_error_type(raw_type) -> str:
    """把模型自由填写的中英文错误类型归一到 7 个标准类型。"""
    text = re.sub(r"\s+", "", str(raw_type or "").strip().lower())
    if not text:
        return "grammar"
    for error_type, keywords in _ERROR_TYPE_RULES:
        if any(re.sub(r"\s+", "", keyword) in text for keyword in keywords):
            return error_type
    return "grammar"


def _error_label(raw_type: str, error_type: str) -> str:
    """展示用类型名：优先用模型写的中文类型（如「时态错误」），否则回退标准名。"""
    label = re.sub(r"\s*[（(][^）)]*[）)]\s*$", "", str(raw_type or "")).strip()
    if not label or not re.search(r"[\u4e00-\u9fff]", label):
        return ERROR_TYPE_LABELS.get(error_type, error_type)
    return label[:20]


def _as_float(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        match = re.search(r"-?\d+(?:\.\d+)?", value)
        if match:
            try:
                return float(match.group())
            except ValueError:
                return None
    return None


def _clamp(value, low, high):
    return max(low, min(high, value))


def band_for_score(score, rubric_config: dict) -> str:
    if score is None:
        return "未评分"
    for band in rubric_config.get("bands", []):
        if band.get("min_score", 0) <= score <= band.get("max_score", 0):
            return band.get("name", "")
    return rubric_config.get("bands", [{}])[0].get("name", "") if rubric_config.get("bands") else ""


def _clean_text(value, limit: int = 4000) -> str:
    text = str(value or "").replace("\r\n", "\n").strip()
    return truncate(text, limit) if limit else text


def normalize_error(item) -> dict | None:
    if not isinstance(item, dict):
        return None
    original = _clean_text(item.get("original") or item.get("sentence") or item.get("错误"), 300)
    corrected = _clean_text(item.get("corrected") or item.get("correction") or item.get("修改"), 300)
    if not original and not corrected:
        return None
    raw_type = str(item.get("type") or item.get("类型") or "").strip()
    error_type = canonical_error_type(raw_type)
    if error_type not in ERROR_TYPES:
        error_type = "grammar"
    return {
        "original": original,
        "corrected": corrected,
        "type": error_type,
        "type_label": _error_label(raw_type, error_type),
        "explanation": _clean_text(item.get("explanation") or item.get("说明") or "", 400),
    }


def normalize_report(
    raw: dict,
    rubric_config: dict,
    scoring_enabled: bool = True,
    handwriting: dict | None = None,
) -> dict:
    """把 AI 返回的 JSON 收敛成稳定结构（内容分 + 书写加减分）。"""
    raw = raw if isinstance(raw, dict) else {}
    max_score = int(rubric_config.get("max_score") or 0)

    content_score = None
    handwriting_adjustment = None
    total_score = None
    band = "未评分"
    if scoring_enabled:
        content = _as_float(raw.get("content_score"))
        if content is None:
            content = _as_float(raw.get("total_score"))
        # 模型没给分数时保持「未评分」，不能悄悄记成 0 分
        if content is not None:
            content_score = int(round(_clamp(content, 0, max_score)))

            # 书写加减分由后端按卷面五维平均分统一计算，模型给的值一律不采用
            average = 0.0
            if handwriting:
                try:
                    average = float(handwriting.get("average", 0) or 0)
                except (TypeError, ValueError):
                    average = 0.0
            handwriting_adjustment = handwriting_adjustment_for(average)
            total_score = int(round(_clamp(content_score + handwriting_adjustment, 0, max_score)))
            # 档位印在「作文内容得分」一行，必须与内容分对应，不能跟着总分走
            band = band_for_score(content_score, rubric_config)

    errors = []
    for item in raw.get("errors") or raw.get("error_list") or []:
        normalized = normalize_error(item)
        if normalized:
            errors.append(normalized)
    errors = errors[:60]

    polish = []
    for item in raw.get("sentence_polish") or raw.get("polish") or []:
        if not isinstance(item, dict):
            continue
        original = _clean_text(item.get("original") or item.get("sentence"), 400)
        polished = _clean_text(item.get("polished") or item.get("revised"), 400)
        if not original and not polished:
            continue
        polish.append(
            {
                "original": original,
                "polished": polished,
                "note": _clean_text(item.get("note") or item.get("explanation") or "", 400),
            }
        )
    polish = polish[:40]

    glossary = []
    for item in raw.get("glossary") or []:
        if not isinstance(item, dict):
            continue
        expression = _clean_text(item.get("expression") or "", 80).strip()
        meaning = _clean_text(item.get("meaning") or "", 60).strip()
        if expression and meaning:
            glossary.append({"expression": expression, "meaning": meaning})
    glossary = glossary[:20]

    corpus = []
    for item in raw.get("corpus") or []:
        if isinstance(item, str):
            expression, meaning, usage = item.strip(), "", ""
        elif isinstance(item, dict):
            expression = _clean_text(item.get("expression") or item.get("phrase"), 200)
            meaning = _clean_text(item.get("meaning") or item.get("中文"), 200)
            usage = _clean_text(item.get("usage") or item.get("example") or "", 300)
        else:
            continue
        if expression:
            corpus.append({"expression": expression, "meaning": meaning, "usage": usage})
    corpus = corpus[:30]

    spelling_errors = []
    for item in raw.get("spelling_errors") or []:
        if isinstance(item, dict):
            wrong = _clean_text(item.get("wrong") or item.get("original") or "", 60).strip()
            right = _clean_text(item.get("right") or item.get("corrected") or "", 60).strip()
        elif isinstance(item, str):
            wrong, right = item.strip(), ""
        else:
            continue
        if wrong:
            spelling_errors.append({"wrong": wrong, "right": right})
    spelling_errors = spelling_errors[:8]

    handwriting_average = None
    if handwriting:
        try:
            handwriting_average = round(float(handwriting.get("average", 0) or 0), 1)
        except (TypeError, ValueError):
            handwriting_average = None

    # 读后续写专用：情节梗概 / 情节判断（真实性 + 贴合主题）/ 叙述节奏观察（不计分）
    plot_summary = _clean_text(raw.get("plot_summary") or raw.get("plot_outline") or "", 600)
    plot_judgement = _clean_text(raw.get("plot_judgement") or raw.get("plot_check") or "", 600)
    pacing_note = _clean_text(raw.get("pacing_note") or raw.get("pacing") or "", 400)

    # 语料里的高分高级句式（每篇一条）
    pattern_raw = raw.get("sentence_pattern")
    sentence_pattern = None
    if isinstance(pattern_raw, dict):
        pattern = _clean_text(pattern_raw.get("pattern") or pattern_raw.get("skeleton"), 200).strip()
        example = _clean_text(pattern_raw.get("example") or pattern_raw.get("sample"), 400).strip()
        if pattern or example:
            sentence_pattern = {
                "pattern": pattern,
                "meaning": _clean_text(pattern_raw.get("meaning") or pattern_raw.get("note"), 200).strip(),
                "example": example,
                "usage": _clean_text(pattern_raw.get("usage") or pattern_raw.get("where"), 200).strip(),
            }

    return {
        "content_score": content_score,
        "handwriting_adjustment": handwriting_adjustment,
        "handwriting_average": handwriting_average,
        "handwriting": handwriting or {},
        "handwriting_note": _clean_text(raw.get("handwriting_note") or "", 400),
        "total_score": total_score,
        "max_score": max_score,
        "band": band,
        "overall_comment": _clean_text(raw.get("overall_comment") or raw.get("overall") or "", 2000),
        "errors": errors,
        "sentence_polish": polish,
        "polished_essay": _clean_text(raw.get("polished_essay") or raw.get("revised_essay") or "", 8000),
        "glossary": glossary,
        "corpus": corpus,
        "sentence_pattern": sentence_pattern,
        "plot_summary": plot_summary,
        "plot_judgement": plot_judgement,
        "pacing_note": pacing_note,
        "spelling_errors": spelling_errors,
        "teacher_note": _clean_text(raw.get("teacher_note") or "", 500),
    }


# ---------------------------------------------------------------------------
# Markdown 渲染
# ---------------------------------------------------------------------------


def _cell(value) -> str:
    text = str(value if value is not None else "").replace("\r\n", "\n").replace("\n", " ").strip()
    return text.replace("|", "\\|") or "—"


_CN_NUMERALS = [
    "一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二",
]


def _section(index: int, title: str) -> str:
    numeral = _CN_NUMERALS[index - 1] if 0 < index <= len(_CN_NUMERALS) else str(index)
    return f"## {numeral}、{title}"


def _handwriting_sentence(handwriting: dict | None) -> str:
    if not handwriting:
        return ""
    try:
        average = float(handwriting.get("average", 0) or 0)
    except (TypeError, ValueError):
        average = 0.0
    comment = str(handwriting.get("comment") or "").strip()
    text = f"书写 {average:.1f}/10"
    if comment:
        text += f"，{comment.rstrip('。')}"
    return text + "。"


def _flat(text: str) -> str:
    """压平空白与引号，便于判断片段是否真的出自原文。"""
    text = (text or "").replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return " ".join(text.split()).strip().lower()


def _from_essay(fragment: str, essay: str) -> bool:
    frag = _flat(fragment)
    if len(frag) < 8:
        return False
    return frag in _flat(essay)


_GLOSS_STOP = {
    "i", "we", "he", "she", "they", "it", "this", "that", "these", "those", "there",
    "my", "his", "her", "their", "our", "your", "the", "a", "an", "me", "us", "them", "him",
    "and", "but", "so", "as", "while", "when", "before", "after",
}


def _apply_glossary(text: str, glossary: list[dict] | None) -> str:
    """按 glossary 精确加粗并追加（释义），彻底避开模型把释义插在词组中间的问题。"""
    if not text or not glossary:
        return text

    def fix(chunk: str) -> str:
        result = chunk
        for item in glossary:
            expression = (item.get("expression") or "").strip()
            meaning = (item.get("meaning") or "").strip()
            if not expression or not meaning:
                continue
            pattern = _compile(r"(?<![A-Za-z*])(" + re.escape(expression) + r")(?![A-Za-z*])", re.I)
            match = pattern.search(result)
            if not match:
                continue
            start, end = match.span(1)
            # 已经加粗或在括号里，跳过
            if result[max(0, start - 2):start] == "**" or result[end:end + 2] == "**":
                continue
            after = result[end:].lstrip()
            suffix = "" if after.startswith(("（", "(")) else f"（{meaning}）"
            result = result[:start] + f"**{result[start:end]}**" + suffix + result[end:]
        return result

    # 已加粗的片段原样保留，避免在 **…** 里面再套一层加粗
    parts = _BOLD_SPLIT_RE.split(text)
    return "".join(
        part if part.startswith("**") and part.endswith("**") else fix(part)
        for part in parts
    )


def _bold_glossed(text: str, corpus: list[dict] | None = None, fallback_words: int = 4) -> str:
    """只要词块后面带了中文括号释义，就把这个词块加粗。

    优先按语料表精确匹配（长词块优先），匹配不到时退化为「紧邻括号的最后几个英文词」。
    """
    if not text:
        return text

    expressions: list[str] = []
    for item in corpus or []:
        expression = (item.get("expression") or "").strip()
        expression = re.sub(r"\s*(sb\.|sth\.)\s*$", "", expression, flags=re.I).strip()
        if expression and len(expression) >= 3:
            expressions.append(expression)
    expressions.sort(key=len, reverse=True)

    def fix(chunk: str) -> str:
        result = chunk
        for match in reversed(list(_GLOSS_RE.finditer(chunk))):
            gloss = match.group(1)
            if not re.search(r"[\u4e00-\u9fff]", gloss):
                continue
            before = result[: match.start()]
            # 已经加粗的短语不再处理
            if before.rstrip().endswith("**"):
                continue
            chosen = ""
            for expression in expressions:
                pattern = _compile(r"(?<![A-Za-z])" + re.escape(expression) + r"\s*$", re.I)
                if pattern.search(before):
                    chosen = expression
                    break
            if not chosen:
                words = re.findall(r"[A-Za-z][A-Za-z'’\-]*", before)
                if not words:
                    continue
                chosen = " ".join(words[-fallback_words:])
                # 别把句首主语/连词包进来
                while chosen.split() and chosen.split()[0].lower() in _GLOSS_STOP:
                    chosen = " ".join(chosen.split()[1:])
                if len(chosen.split()) < 2:
                    continue
            if "**" in chosen:
                continue
            start = before.rfind(chosen)
            if start < 0:
                continue
            result = result[:start] + "**" + chosen + "**" + result[start + len(chosen):]
        return result

    parts = _BOLD_SPLIT_RE.split(text)
    return "".join(part if (part.startswith("**") and part.endswith("**")) else fix(part) for part in parts)


def _bold_new_words(polished: str, corpus: list[dict], min_spans: int = 6, max_spans: int = 10) -> str:
    """保证润色全文里的生词被加粗并带中文释义。

    模型偶尔只加粗不加释义，或者整篇一个都没加粗。这里按语料表做一次确定性校正：
    已有加粗段保留；不足 min_spans 时，用语料里的词块把文中出现的第一处补上并附释义。
    """
    text = polished or ""
    if not text:
        return text

    parts = _BOLD_SPLIT_RE.split(text)
    spans = sum(1 for part in parts if part.startswith("**") and part.endswith("**"))

    meanings: dict[str, str] = {}
    expressions: list[str] = []
    for item in corpus or []:
        expression = (item.get("expression") or "").strip()
        if not expression:
            continue
        cleaned = re.sub(r"\s*(sb\.|sth\.)\s*$", "", expression, flags=re.I).strip()
        meanings[cleaned.lower()] = (item.get("meaning") or "").strip()
        if cleaned:
            expressions.append(cleaned)

    # 先给已有的加粗补释义（模型经常只加粗）
    for index, part in enumerate(parts):
        if not (part.startswith("**") and part.endswith("**")):
            continue
        inner = part[2:-2].strip()
        following = parts[index + 1] if index + 1 < len(parts) else ""
        if following.lstrip().startswith(("（", "(")):
            continue
        meaning = meanings.get(inner.lower()) or meanings.get(re.sub(r"\s*(sb\.|sth\.)$", "", inner, flags=re.I).lower())
        if meaning:
            parts[index] = f"**{inner}**（{meaning}）"

    if spans >= min_spans:
        return "".join(parts)

    # 再补足到 min_spans
    def add_one(part: str) -> str:
        nonlocal spans
        if spans >= min_spans or not part:
            return part
        for expression in expressions:
            if spans >= min_spans or spans >= max_spans:
                break
            # 跳过已经加粗的片段，只在普通文本里找
            chunks = _BOLD_SPLIT_RE.split(part)
            for index, chunk in enumerate(chunks):
                if chunk.startswith("**") and chunk.endswith("**"):
                    continue
                pattern = _compile(r"(?<![A-Za-z])" + re.escape(expression) + r"(?![A-Za-z])", re.I)
                match = pattern.search(chunk)
                if not match:
                    continue
                matched = match.group(0)
                following = chunk[match.end():].lstrip()
                meaning = meanings.get(expression.lower(), "")
                if following.startswith(("（", "(")):
                    replacement = f"**{matched}**"
                elif meaning:
                    replacement = f"**{matched}**（{meaning}）"
                else:
                    replacement = f"**{matched}**"
                chunks[index] = chunk[: match.start()] + replacement + chunk[match.end():]
                spans += 1
                part = "".join(chunks)
                break
        return part

    for index, part in enumerate(parts):
        if part.startswith("**") and part.endswith("**"):
            continue
        parts[index] = add_one(part)
    return "".join(parts)


INNOVATIVE_LEVELS = ("基础巩固", "主力层", "高阶拔尖")

# 模型偶尔还会写旧层级名，这里统一收敛到学案的三条水平轨道
_LEVEL_ALIASES = {
    "基础层": "基础巩固",
    "基础": "基础巩固",
    "拔尖层": "高阶拔尖",
    "拔尖": "高阶拔尖",
    "高阶": "高阶拔尖",
    "主力": "主力层",
}


def _canonical_level(raw_level) -> str:
    text = str(raw_level or "").strip()
    if text in INNOVATIVE_LEVELS:
        return text
    return _LEVEL_ALIASES.get(text, "")


def _innovative_level(score, essay_type: str) -> str:
    """模型没给层级时按预估分分层（应用文 15 分制、读后续写 25 分制）。"""
    if score is None:
        return ""
    if essay_type == "小作文":
        return "基础巩固" if score <= 10 else ("主力层" if score <= 12 else "高阶拔尖")
    return "基础巩固" if score <= 15 else ("主力层" if score <= 20 else "高阶拔尖")


# 应用文评分对照表固定四行（名称 / 审题与写作要求 / 满分），合计 15 分
_APPLIED_DIMENSIONS: tuple[tuple[str, str, int], ...] = (
    ("内容要点与立场", "目的、要点、文化立场", 5),
    ("语气与读者意识", "对谁说话、语气是否得体", 3),
    ("语言准确与丰富度", "词汇与语法准确自然", 4),
    ("段落顺序与衔接", "主次清楚、过渡自然", 3),
)

# 硬伤「当场订正」的三种练习形式
FIX_MODES = ("fill", "strike", "rewrite")
FIX_MODE_LABELS = {
    "fill": "填空",
    "strike": "划掉错误项",
    "rewrite": "整句改写",
}


def _canonical_fix_mode(raw_mode) -> str:
    text = str(raw_mode or "").strip().lower()
    if text in FIX_MODES:
        return text
    for mode, label in FIX_MODE_LABELS.items():
        if label in str(raw_mode or ""):
            return mode
    return "rewrite"


def _align_applied_dimensions(dimensions: list[dict]) -> list[dict]:
    """应用文把评分项对齐到固定四行（名称/要求/满分由系统定，模型只给得分与评语）。

    模型给的行数不够时不强行补行——补出来的 0 分会污染总分，交给提示词约束。
    """
    if len(dimensions) < len(_APPLIED_DIMENSIONS):
        return dimensions

    def pick(name: str, index: int) -> dict | None:
        for item in dimensions:
            if str(item.get("name") or "").strip() == name:
                return item
        return dimensions[index] if index < len(dimensions) else None

    aligned: list[dict] = []
    for index, (name, requirement, max_value) in enumerate(_APPLIED_DIMENSIONS):
        source = pick(name, index) or {}
        try:
            score = float(source.get("score", 0) or 0)
        except (TypeError, ValueError):
            score = 0.0
        aligned.append(
            {
                "name": name,
                "requirement": requirement,
                "max": max_value,
                "score": _num(_clamp(score, 0, max_value)),
                "reason": str(source.get("reason") or ""),
                "focus": bool(source.get("focus")),
            }
        )
    return aligned


def _sheet_text(value, limit: int = 300) -> str:
    """精批单字段一律压成单行纯文本：去掉模型偶尔带上的加粗、代码标记与换行。"""
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = text.replace("`", "").replace("\n", " ")
    text = " ".join(text.split())
    return truncate(text, limit) if limit else text


def _sheet_lines(value, limit: int, item_limit: int = 300) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    items = [_sheet_text(item, item_limit) for item in value if isinstance(item, str)]
    return [item for item in items if item][:limit]


def _num(value):
    """评分项里的数字统一收敛：整数存 int，带小数才留一位小数。"""
    number = _as_float(value)
    if number is None:
        return 0
    return int(number) if abs(number - round(number)) < 0.01 else round(number, 1)


def _dimension_sum(dimensions: list[dict], max_score: int) -> int | None:
    """评分项满分合计等于试卷满分时返回 Σ 得分；模型漏项或多给时返回 None，不覆盖原分。"""
    if not dimensions or not max_score:
        return None
    if abs(sum(item["max"] for item in dimensions) - max_score) > 0.01:
        return None
    total = sum(float(item["score"]) for item in dimensions)
    # 允许 0.5 步长，但总分必须是整数：四舍五入（0.5 进位），不再用银行家舍入
    return int(max(0.0, min(float(max_score), total + 0.5)))


# 评分项对应的「审题与写作要求」，模型没给时按评分项名称补齐
_DIM_REQUIREMENTS = {
    "内容要点与立场": "目的、要点、文化立场",
    "语气与读者意识": "对谁说话、语气是否得体",
    "语言准确与丰富度": "词汇与语法准确自然",
    "段落顺序与衔接": "主次清楚、过渡自然",
    "内容与情节": "情节题眼、伏笔、人物一致",
    "结构与衔接": "段落任务、接缝与呼应",
    "语言表达": "词汇、语法与句式",
}


def _normalize_sheet(raw_sheet) -> dict:
    """把模型返回的 sheet 收敛成【批改与订正单】结构，缺什么字段都补成空值。"""
    sheet = raw_sheet if isinstance(raw_sheet, dict) else {}

    # A 类：本阶段重点修改（点拨 + 二选一，不给成品句）
    fixes_a = []
    for item in sheet.get("fixes_a") or []:
        if not isinstance(item, dict):
            continue
        original = _sheet_text(item.get("original"), 300)
        if not original:
            continue
        chunks = []
        for chunk in item.get("chunks") or []:
            if not isinstance(chunk, dict):
                continue
            slot = _sheet_text(chunk.get("slot") or chunk.get("target"), 40)
            options = []
            for option in chunk.get("options") or []:
                if isinstance(option, dict):
                    option_text = _sheet_text(option.get("text") or option.get("phrase"), 120)
                    label = _sheet_text(option.get("label"), 20)
                else:
                    option_text, label = _sheet_text(option, 120), ""
                if option_text:
                    options.append({"text": option_text, "label": label})
            if slot and options:
                chunks.append({"slot": slot, "options": options[:2]})
        fixes_a.append(
            {
                "original": original,
                "tag": _sheet_text(item.get("tag") or item.get("label"), 20),
                "hint": _sheet_text(item.get("hint") or item.get("prompt"), 200),
                "chunks": chunks[:2],
            }
        )

    # B 类：用词与语法硬伤（直接指出 + 当场订正）
    fixes_b = []
    for item in sheet.get("fixes_b") or []:
        if not isinstance(item, dict):
            continue
        original = _sheet_text(item.get("original"), 300)
        explain = _sheet_text(item.get("explain") or item.get("issue"), 200)
        fix = _sheet_text(item.get("fix") or item.get("correction"), 200)
        if not (original or explain or fix):
            continue
        fix_mode = _canonical_fix_mode(item.get("fix_mode") or item.get("mode"))
        fix_blank = _sheet_text(item.get("fix_blank") or item.get("blank"), 200)
        if fix_mode == "fill" and "___" not in fix_blank:
            # 没有可用的填空句就退回整句改写，避免印出一条没法做的练习
            fix_mode, fix_blank = "rewrite", ""
        fixes_b.append(
            {
                "original": original,
                "tag": _sheet_text(item.get("tag") or item.get("label"), 20),
                "explain": explain,
                "fix": fix,
                "fix_mode": fix_mode,
                "fix_blank": fix_blank,
            }
        )

    # 写得好的地方：固定 2 条，每条引用学生原词句 + 具体肯定
    highlights = []
    for item in sheet.get("highlights") or []:
        if isinstance(item, str):
            quote, praise = "", item.strip()
        elif isinstance(item, dict):
            quote = _sheet_text(item.get("quote") or item.get("original"), 120)
            praise = _sheet_text(item.get("praise") or item.get("comment") or item.get("text"), 120)
        else:
            continue
        if not (quote or praise):
            continue
        highlights.append({"quote": quote, "praise": praise})
    highlights = highlights[:2]

    task = sheet.get("rewrite_task")
    task = task if isinstance(task, dict) else {}

    dimensions = []
    for item in sheet.get("dimensions") or []:
        if not isinstance(item, dict):
            continue
        name = _sheet_text(item.get("name") or item.get("item"), 40)
        max_value = _as_float(item.get("max") or item.get("max_score"))
        score = _as_float(item.get("score"))
        if not name or max_value is None or score is None:
            continue
        requirement = _sheet_text(item.get("requirement"), 40) or _DIM_REQUIREMENTS.get(name, "")
        dimensions.append(
            {
                "name": name,
                "requirement": requirement,
                "max": _num(max_value),
                "score": _num(score),
                "reason": _sheet_text(item.get("reason") or item.get("evidence"), 120),
                "focus": bool(item.get("focus")),
            }
        )
    # 模型没标重点行时，取得分率最低的一项当重点
    if dimensions and not any(item["focus"] for item in dimensions):
        lowest = min(dimensions, key=lambda item: (item["score"] / item["max"]) if item["max"] else 1)
        lowest["focus"] = True

    drill = sheet.get("drill")
    drill = drill if isinstance(drill, dict) else {"stem": drill} if drill else {}

    return {
        "focus": _sheet_text(sheet.get("focus"), 24),
        "dimensions": dimensions[:5],
        "handwriting_tip": _sheet_text(sheet.get("handwriting_tip"), 200),
        "highlights": highlights,
        "fixes_a": fixes_a[:2],
        "fixes_b": fixes_b[:3],
        "drill": {
            "stem": _sheet_text(drill.get("stem"), 260),
            "lines": int(_clamp(_as_float(drill.get("lines")) or 2, 1, 2)),
        },
        "ai_boundary": _sheet_text(sheet.get("ai_boundary"), 200),
        "teacher_tags": _sheet_lines(sheet.get("teacher_tags"), 2, 20),
        "teacher_verdict": _sheet_text(sheet.get("teacher_verdict"), 80),
        "teacher_alert": _sheet_text(sheet.get("teacher_alert"), 160),
        "review_targets": _sheet_lines(sheet.get("review_targets"), 2, 40),
        "task": {
            "target": _sheet_text(task.get("target"), 160),
            "constraints": _sheet_lines(task.get("constraints"), 3, 200),
        },
    }


def sheet_is_empty(sheet: dict | None) -> bool:
    """模型没给出任何可用内容时视为空订正单。"""
    if not isinstance(sheet, dict):
        return True
    if sheet.get("dimensions") or sheet.get("fixes_a") or sheet.get("fixes_b"):
        return False
    if sheet.get("drill", {}).get("stem") or sheet.get("ai_boundary"):
        return False
    task = sheet.get("task") or {}
    return not (task.get("target") or task.get("constraints"))


def normalize_innovative(
    raw: dict,
    rubric_config: dict,
    essay_type: str = "",
    handwriting: dict | None = None,
    handwriting_strict: bool = True,
) -> dict:
    """创新模式：收敛成「精批单」结构。

    保留分数、档位与教师端统计用的错误记录；不保留润色全文、逐句精修与语料——
    这些正是创新模式明确不许代写的内容。
    """
    raw = raw if isinstance(raw, dict) else {}
    report = normalize_report(raw, rubric_config, True, handwriting=handwriting)
    report["mode"] = "innovative"
    sheet = _normalize_sheet(raw.get("sheet"))
    if essay_type == "小作文":
        # 应用文学案固定四行评分项（5/3/4/3），名称与满分由系统定，模型只给得分与评语
        sheet["dimensions"] = _align_applied_dimensions(sheet.get("dimensions") or [])
    # 评分项满分合计等于试卷满分时以 Σ 为准，模型给的 content_score 只作参考
    content = _dimension_sum(sheet.get("dimensions") or [], report["max_score"])
    if content is not None:
        report["content_score"] = content
        report["total_score"] = int(
            round(_clamp(content + (report["handwriting_adjustment"] or 0), 0, report["max_score"]))
        )
        report["band"] = band_for_score(content, rubric_config)
    report["level"] = _canonical_level(raw.get("level")) or _innovative_level(report["content_score"], essay_type)
    report["polished_essay"] = ""
    report["sentence_polish"] = []
    report["corpus"] = []
    report["glossary"] = []
    report["overall_comment"] = ""
    if not handwriting_strict and report["content_score"] is not None:
        # 卷面严评关闭：不因书写加减分，也不在精批单里评价卷面
        report["handwriting_adjustment"] = 0
        report["handwriting_note"] = ""
        report["total_score"] = int(max(0, min(report["max_score"], report["content_score"])))
    # 分数、档位、层级由系统统一给，模型不重复写
    sheet["score"] = report["total_score"]
    sheet["max_score"] = report["max_score"]
    sheet["band"] = report["band"]
    sheet["level"] = report["level"]
    sheet["handwriting"] = handwriting or {}
    raw_sheet = raw.get("sheet") if isinstance(raw.get("sheet"), dict) else {}
    sheet["level_note"] = _sheet_text(raw_sheet.get("level_note"), 16)
    if not sheet.get("focus"):
        focus_row = next((item for item in sheet.get("dimensions") or [] if item["focus"]), None)
        sheet["focus"] = focus_row["name"] if focus_row else ""
    # 5 分钟手写重写：按重写篇幅给 2–5 行，模型给的取值收敛到这个区间
    lines = _as_float(raw_sheet.get("write_lines"))
    sheet["write_lines"] = int(_clamp(lines, 2, 5)) if lines else 3
    report["sheet"] = sheet
    return report


def handwriting_line(handwriting: dict | None) -> str:
    """卷面五维 + 平均分的一行文本（评分表、精批单与前端共用）。"""
    if not handwriting:
        return ""
    dims = []
    for key in HANDWRITING_KEYS:
        try:
            value = int(round(float(handwriting.get(key, 0) or 0)))
        except (TypeError, ValueError):
            value = 0
        dims.append(f"{HANDWRITING_LABELS.get(key, key)} {value}")
    try:
        average = float(handwriting.get("average", 0) or 0)
    except (TypeError, ValueError):
        average = 0.0
    return "、".join(dims) + f"，平均 {average:.1f} / 10"


def _fix_exercise_line(item: dict) -> str:
    """硬伤「当场订正」的三种练习形式（填空 / 划掉错误项 / 整句改写）。

    学生端只给练习，不直接印答案；标准答案留在 ``item["fix"]`` 里供教师留存核对。
    """
    mode = _canonical_fix_mode(item.get("fix_mode"))
    label = FIX_MODE_LABELS.get(mode, "整句改写")
    if mode == "fill" and item.get("fix_blank"):
        return f"   当场订正（{label}）：{item['fix_blank']}"
    if mode == "strike" and item.get("original"):
        return f"   当场订正（{label}）：{item['original']}"
    return f"   当场订正（{label}）："


def _render_innovative_markdown(report: dict) -> str:
    """创新模式 Markdown：抬头横幅已带标题，正文按【批改与订正单】结构逐块输出。"""
    sheet = report.get("sheet") or {}
    if sheet_is_empty(sheet):
        return "（模型未返回订正单正文，请重新批改。）\n"

    lines: list[str] = []
    section = 0

    def open_section(title: str) -> None:
        nonlocal section
        section += 1
        lines.extend([_section(section, title), ""])

    score = sheet.get("score")

    # ---- 一、整体评价与亮点 ----
    open_section("整体评价与亮点")
    head = f"档次与得分：{sheet.get('band', '')}"
    if score is not None:
        head += f"（实考 {score} / {sheet.get('max_score')} 分）"
    if sheet.get("level"):
        head += f"　当前水平轨道：{sheet['level']}"
        if sheet.get("level_note"):
            head += f" · {sheet['level_note']}"
    lines.append(head)
    lines.append("")
    review_targets = sheet.get("review_targets") or []
    lines.append(
        "复查记录：首次记录，已记下下次盯紧的 %d 个点" % len(review_targets) if review_targets else "复查记录：首次记录"
    )
    if sheet.get("handwriting_tip"):
        lines.extend(["", f"卷面提醒：{sheet['handwriting_tip']}"])
    hw_line = handwriting_line(sheet.get("handwriting"))
    if hw_line:
        lines.extend(["", f"卷面评估（衡水体）：{hw_line}"])
    highlights = sheet.get("highlights") or []
    if highlights:
        lines.append("")
        lines.append("写得好的地方：")
        for index, item in enumerate(highlights, start=1):
            quote = str(item.get("quote") or "").strip()
            praise = str(item.get("praise") or "").strip()
            text = f"{index}. "
            if quote:
                text += f"“{quote}” "
            lines.append(text + praise)
    lines.append("")

    # ---- 二、高考评分对照表 ----
    dimensions = sheet.get("dimensions") or []
    if dimensions:
        open_section("高考评分对照表（黄底项为本阶段练习重点）")
        lines.extend(
            ["| 高考评分项 | 审题与写作要求 | 参考分 | 老师评语 |", "| --- | --- | --- | --- |"]
        )
        for index, item in enumerate(dimensions, start=1):
            name = f"{index}. {item.get('name')}" + ("（重点）" if item.get("focus") else "")
            score_text = f"{item.get('score')} / {item.get('max')} 分"
            lines.append(
                f"| {_cell(name)} | {_cell(item.get('requirement'))} | {_cell(score_text)} | {_cell(item.get('reason'))} |"
            )
        lines.append("")

    # ---- 三、重点修改清单 ----
    fixes_a = sheet.get("fixes_a") or []
    fixes_b = sheet.get("fixes_b") or []
    if fixes_a or fixes_b:
        open_section("重点修改清单（先自己判断，再动笔）")
        if fixes_a:
            lines.extend([f"**A. 本阶段重点修改（{len(fixes_a)} 处 · 点拨与选择）**", ""])
            for index, item in enumerate(fixes_a, start=1):
                tag = f" `{item['tag']}`" if item.get("tag") else ""
                lines.append(f"{index}. 原句：{item.get('original', '')}{tag}")
                if item.get("hint"):
                    lines.append(f"   想一想：{item['hint']}")
                for chunk in item.get("chunks") or []:
                    options = []
                    for position, option in enumerate(chunk.get("options") or []):
                        label = option.get("label") or ("进阶" if position else "")
                        options.append((option.get("text") or "") + (f"（{label}）" if label else ""))
                    lines.append(f"   【替 {chunk.get('slot')}】" + " 或 ".join(options))
                lines.append("   我的决定：□ 采纳　□ 改一改再用　□ 保留原句（理由：____________________）")
                lines.append("")
        if fixes_b:
            lines.extend([f"**B. 用词与语法硬伤（{len(fixes_b)} 处 · 直接指出 + 当场订正）**", ""])
            for index, item in enumerate(fixes_b, start=len(fixes_a) + 1):
                tag = f" `{item['tag']}`" if item.get("tag") else ""
                lines.append(f"{index}. 原句：{item.get('original', '')}{tag}")
                if item.get("explain"):
                    lines.append(f"   直接指出：{item['explain']}")
                lines.append(_fix_exercise_line(item))
                lines.append("   ________________________________________")
                lines.append("")
        else:
            lines.extend(["**B. 用词与语法硬伤**：无明显硬伤。", ""])

    # ---- 四、2 分钟语境迁移小练 ----
    drill = sheet.get("drill") or {}
    if drill.get("stem"):
        open_section("2 分钟语境迁移小练")
        lines.extend([f"题干：{drill['stem']}", "", "作答：", ""])
        lines.extend(["________________________________________"] * int(drill.get("lines") or 2))
        lines.append("")

    # ---- 五、给 AI 挑刺 & 5 分钟手写重写 ----
    task = sheet.get("task") or {}
    open_section("给 AI 挑刺 & 5 分钟无 AI 手写重写")
    if sheet.get("ai_boundary"):
        lines.extend([f"1. 拿不准的地方（请和老师、同桌商量）：{sheet['ai_boundary']}", ""])
    else:
        lines.extend(["1. 拿不准的地方（请和老师、同桌商量）：本次无", ""])
    lines.append("2. 给 AI 挑刺：我觉得上面 AI 有 1 条修改意见不够准确，或者没理解我的原意，它是：")
    lines.extend(["", "________________________________________", ""])
    if task.get("target") or task.get("constraints"):
        lines.append(f"3. 5 分钟无 AI 手写重写（行距 1cm，虚线为衡水体辅助线）：{task.get('target', '')}")
        for constraint in task.get("constraints") or []:
            lines.append(f"   - {constraint}")
        lines.extend([""] + ["________________________________________"] * int(sheet.get("write_lines") or 3))
        lines.append("")
    lines.append("**教师批注**：________________________________________")

    # ---- 教师留存 ----
    tags = sheet.get("teacher_tags") or []
    verdict = sheet.get("teacher_verdict") or ""
    alert = sheet.get("teacher_alert") or ""
    answer_key = [
        f"{index}. {item.get('fix')}"
        for index, item in enumerate(fixes_b, start=len(fixes_a) + 1)
        if item.get("fix")
    ]
    if tags or verdict or alert or review_targets or answer_key:
        lines.extend(["", "---", "", "**教师留存 · 下次批改复查提醒**", ""])
        if tags:
            lines.append("班级共性问题归类：" + " ／ ".join(tags))
        if verdict:
            lines.append(f"判档核对：{verdict}")
        if alert:
            lines.append(f"面批提醒：{alert}")
        if review_targets:
            lines.append("下次复查要点：" + "；".join(review_targets))
        if answer_key:
            lines.append("硬伤订正参考答案：" + "　".join(answer_key))
    return "\n".join(lines).strip() + "\n"


def render_markdown(
    report: dict,
    *,
    student_name: str,
    essay_type: str,
    rubric_config: dict,
    word_count: int,
    handwriting: dict | None = None,
    essay_text: str = "",
) -> str:
    if report.get("mode") == "innovative":
        return _render_innovative_markdown(report)

    name = student_name or "未命名学生"
    max_score = report.get("max_score") or rubric_config.get("max_score") or 0
    lines: list[str] = [
        f"# {name}的{essay_type}批改报告",
        "",
        f"- 评分标准：{rubric_config.get('name', '')}（{rubric_config.get('score_hint', '')}）",
        f"- 词数：{word_count}",
    ]
    if report.get("total_score") is None:
        lines.append("- 本次评分：未评分（仅发展性反馈）")
    else:
        lines.append(
            f"- 本次评分：{report['total_score']} / {max_score} · {report.get('band', '')}"
        )
    lines.append("")

    section = 1
    overall = (report.get("overall_comment") or "（AI 未返回整体评价。）").strip()
    handwriting_sentence = _handwriting_sentence(handwriting)
    if handwriting_sentence and "书写" not in overall:
        overall = f"{overall}\n\n{handwriting_sentence}"
    lines.extend([_section(section, "整体评价"), ""])
    # 读后续写：整体评价必须先交代情节梗概与情节判断，叙述节奏只作反馈
    if report.get("plot_summary"):
        lines.append(f"**情节梗概**：{report['plot_summary']}")
        lines.append("")
    if report.get("plot_judgement"):
        lines.append(f"**情节判断**：{report['plot_judgement']}")
        lines.append("")
    if report.get("pacing_note"):
        lines.append(f"**叙述节奏（只作反馈，不计入评分）**：{report['pacing_note']}")
        lines.append("")
    lines.extend([overall, ""])

    section += 1
    lines.extend([_section(section, "评分表"), ""])
    if report.get("total_score") is None:
        lines.append("本次未启用 AI 数字评分，仅提供文字反馈与书写建议。")
    else:
        content = report.get("content_score")
        adjustment = report.get("handwriting_adjustment") or 0
        lines.extend(["| 项目 | 得分 |", "| --- | --- |"])
        lines.append(f"| 作文内容得分 | {content} / {max_score}（{report.get('band', '')}） |")
        if handwriting:
            try:
                average = float(handwriting.get("average", 0) or 0)
            except (TypeError, ValueError):
                average = 0.0
            # 卷面五维评估结果直接写进评分表，供教师点评卷面
            lines.append(f"| 卷面评估（衡水体） | {_cell(handwriting_line(handwriting))} |")
            adjustment_text = f"{adjustment:+d}" if adjustment else "0"
            if adjustment > 0:
                reason = "平均分高于 8.5，加 2 分"
            elif adjustment < 0:
                reason = "平均分低于 7.5，扣 2 分"
            else:
                reason = "平均分在 7.5–8.5 之间，不加减分"
            note = (report.get("handwriting_note") or "").strip().rstrip("。")
            detail = f"{reason}；{note}" if note else reason
            lines.append(f"| 书写加分/扣分 | {adjustment_text}（{_cell(detail)}） |")
        elif adjustment:
            lines.append(f"| 书写加分/扣分 | {adjustment:+d} |")
        else:
            lines.append("| 书写加分/扣分 | 0（卷面评估未提供，请人工复核） |")
        lines.extend(
            [
                "",
                f"总分 = 作文内容得分 ± 书写加分/扣分 = **{report.get('total_score')} / {max_score}**",
            ]
        )
    lines.append("")

    section += 1
    errors = report.get("errors") or []
    lines.extend([_section(section, "具体错误清单"), ""])
    if errors:
        grouped: dict[str, list[dict]] = {}
        for error in errors:
            label = str(error.get("type_label") or error.get("type") or "其他").strip() or "其他"
            grouped.setdefault(label, []).append(error)
        for label, items in grouped.items():
            parts = []
            for error in items[:3]:
                original = str(error.get("original") or "").strip()
                corrected = str(error.get("corrected") or "").strip()
                explanation = str(error.get("explanation") or "").strip().rstrip("。")
                piece = ""
                if original:
                    piece += f"原句“{original}”"
                if corrected:
                    piece += ("，应改为" if piece else "应改为") + f"“{corrected}”"
                if explanation:
                    piece += ("；" if piece else "") + explanation
                if piece:
                    parts.append(piece)
            extra = f"等 {len(items)} 处" if len(items) > 3 else ""
            lines.append(f"**{label}**（{len(items)} 处{extra}）：" + "；".join(parts) + "。")
            lines.append("")
    else:
        lines.append("本篇作文未发现需要单独列出的明显错误。")
        lines.append("")

    section += 1
    polish = report.get("sentence_polish") or []
    if essay_text:
        polish = [
            item for item in polish
            if _from_essay(str(item.get("original") or ""), essay_text)
        ]
    lines.extend([_section(section, "逐句精修"), ""])
    if polish:
        lines.extend(["| 原句 | 精修 | 说明 |", "| --- | --- | --- |"])
        corpus_items = report.get("corpus") or []
        glossary_items = report.get("glossary") or []
        for item in polish:
            polished_cell = _bold_glossed(
                _apply_glossary(str(item.get("polished") or ""), glossary_items), corpus_items
            )
            lines.append(
                f"| {_cell(item.get('original'))} | {_cell(polished_cell)} | {_cell(item.get('note'))} |"
            )
    else:
        lines.append("（AI 未返回逐句精修。）")
    lines.append("")

    section += 1
    glossary_items = report.get("glossary") or []
    polished_text = _apply_glossary(report.get("polished_essay") or "", glossary_items)
    polished_text = _bold_glossed(
        _bold_new_words(polished_text, report.get("corpus") or []),
        report.get("corpus") or [],
    )
    lines.extend([_section(section, "润色后全文"), "", polished_text or "（AI 未返回润色全文。）", ""])

    section += 1
    corpus = report.get("corpus") or []
    lines.extend([_section(section, "语料积累"), ""])
    if corpus:
        for item in corpus:
            expression = str(item.get("expression") or "").strip()
            meaning = str(item.get("meaning") or "").strip()
            usage = str(item.get("usage") or "").strip()
            line = f"- **{expression}**"
            if meaning:
                line += f"（{meaning}）"
            if usage:
                line += f"：{usage}"
            lines.append(line)
    else:
        lines.append("（AI 未返回语料积累。）")
    pattern = report.get("sentence_pattern")
    if pattern:
        lines.append("")
        head = f"**高分句式**：{pattern.get('pattern') or ''}".rstrip()
        if pattern.get("meaning"):
            head += f"（{pattern['meaning']}）"
        lines.append(head)
        if pattern.get("example"):
            lines.append(f"- 例句：{pattern['example']}")
        if pattern.get("usage"):
            lines.append(f"- 用在哪：{pattern['usage']}")
    lines.append("")

    return "\n".join(lines).strip() + "\n"


def summarize_for_teacher(report: dict, student_name: str) -> dict:
    """生成教师学案所需的紧凑学生摘要。"""
    errors = []
    for error in report.get("errors") or []:
        errors.append(
            {
                "type": error.get("type"),
                "type_label": error.get("type_label") or ERROR_TYPE_LABELS.get(error.get("type", ""), "其他"),
                "original": error.get("original"),
                "corrected": error.get("corrected"),
                "explanation": error.get("explanation"),
            }
        )
    return {
        "student_name": student_name,
        "total_score": report.get("total_score"),
        "max_score": report.get("max_score"),
        "band": report.get("band"),
        "content_score": report.get("content_score"),
        "handwriting_adjustment": report.get("handwriting_adjustment"),
        "handwriting_average": report.get("handwriting_average"),
        "handwriting": report.get("handwriting") or {},
        "plot_judgement": report.get("plot_judgement") or "",
        "pacing_note": report.get("pacing_note") or "",
        "errors": errors,
        "spelling_errors": report.get("spelling_errors") or [],
        "teacher_note": report.get("teacher_note") or "",
    }


def summary_to_text(summary: dict) -> str:
    parts = [
        f"### {summary.get('student_name') or '学生'}",
        f"- 得分：{summary.get('total_score')}/{summary.get('max_score')}（{summary.get('band')}）",
    ]
    adjustment = summary.get("handwriting_adjustment")
    if adjustment:
        parts.append(f"- 书写加减分：{adjustment:+d}")
    errors = summary.get("errors") or []
    if errors:
        parts.append("- 错误记录：")
        for error in errors[:12]:
            original = (error.get("original") or "").strip()
            corrected = (error.get("corrected") or "").strip()
            label = error.get("type_label") or "其他"
            line = f"  - [{label}] {original}"
            if corrected:
                line += f" → {corrected}"
            explanation = (error.get("explanation") or "").strip()
            if explanation:
                line += f"（{explanation}）"
            parts.append(line)
    if summary.get("teacher_note"):
        parts.append(f"- 教师备注：{summary['teacher_note']}")
    return "\n".join(parts)
