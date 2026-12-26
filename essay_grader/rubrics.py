# -*- coding: utf-8 -*-
"""双评分标准：高考常规评分标准与 6+1 Traits 评分标准。

两套标准的满分口径与高考一致：读后续写 25 分、小作文 15 分。
6+1 Traits 保留七个分析维度，但按权重折算到 25 / 15 分制。

对外接口
--------
- ``RUBRIC_GAOKAO`` / ``RUBRIC_TRAITS``：标准 id 常量
- ``get_rubric(rubric_id)``：取标准配置（深拷贝）
- ``get_rubric_config(rubric_id, essay_type)``：带满分与维度的配置
- ``build_rubric_prompt(...)``：生成注入 AI 的评分标准说明
- ``public_rubrics()``：``GET /api/config`` 使用的公开结构
"""
from __future__ import annotations

import copy

RUBRIC_GAOKAO = "gaokao"
RUBRIC_TRAITS = "traits"

VALID_RUBRICS = (RUBRIC_GAOKAO, RUBRIC_TRAITS)

# ---------------------------------------------------------------------------
# 高考常规评分标准（五档制）
# ---------------------------------------------------------------------------

# 读后续写（满分 25）：与批改技能 rubric-25 的 A(9) / B(6) / C(10) 对齐
_GAOKAO_CONTINUOUS_DIMENSIONS = [
    {
        "id": "content",
        "name": "内容与情节",
        "english_name": "Content & Plot",
        "max_score": 9,
        "description": "段首句题眼兑现 2／与原文情境人物设定一致 2／伏笔回收与线索照应 2／情节推进与完整性 2／情感线延续与结尾落点 1。",
    },
    {
        "id": "coherence",
        "name": "结构与衔接",
        "english_name": "Organization & Coherence",
        "max_score": 6,
        "description": "段落任务分配与接缝 2／衔接手段的有效性 1.5／叙事结构完整度 1.5／首尾呼应与结尾形态 1。",
    },
    {
        "id": "language",
        "name": "语言表达",
        "english_name": "Language",
        "max_score": 10,
        "description": "词汇准确性 2／词汇恰当性与丰富性 2／语法准确性 2.5／句式多样性与复杂度 2.5／与原文风格协同 1。",
    },
]

# 小作文（满分 15）：与批改技能 rubric 的表 A（交际型）一致；思辨型另有表 B，由提示词按题型选用
_GAOKAO_APPLIED_DIMENSIONS = [
    {
        "id": "content",
        "name": "内容要点",
        "english_name": "Content",
        "max_score": 6,
        "description": "要点齐全＋隐含要点＋逐要点有支撑句；内容定档核心。",
    },
    {
        "id": "language",
        "name": "语言表达",
        "english_name": "Language",
        "max_score": 5,
        "description": "语法准确、词汇质感与句式变化；语言提档关键。",
    },
    {
        "id": "coherence",
        "name": "结构衔接",
        "english_name": "Organization",
        "max_score": 2,
        "description": "三段功能、要点顺序、连接词是否准确。",
    },
    {
        "id": "format",
        "name": "格式得体",
        "english_name": "Format & Appropriateness",
        "max_score": 2,
        "description": "称呼落款、语域、读者意识与礼貌共情；体裁红线在此扣。",
    },
]

# 小作文 · 思辨型（表 B，满分 15）：说理／评析／建言／校报投稿／发言稿观点
_GAOKAO_APPLIED_ARGUMENTATIVE_DIMENSIONS = [
    {
        "id": "content",
        "name": "要点与立场",
        "english_name": "Points & Stance",
        "max_score": 4,
        "description": "要点齐全 2 分＋立场分层 2 分；立场一句话否到底记 S1。",
    },
    {
        "id": "critical",
        "name": "思辨深度",
        "english_name": "Depth of Reasoning",
        "max_score": 4,
        "description": "两条理由分属不同层面＋有机制或依据；让步、举例到具体的人属加分手法，不写不扣。",
    },
    {
        "id": "proposal",
        "name": "建设方案",
        "english_name": "Constructive Proposal",
        "max_score": 2,
        "description": "替代方案是否带数字或工具；空泛的 We should 记 S4。",
    },
    {
        "id": "language",
        "name": "语言表达",
        "english_name": "Language",
        "max_score": 3,
        "description": "至少一处高级结构用得准。",
    },
    {
        "id": "coherence",
        "name": "结构与体裁",
        "english_name": "Organization & Genre",
        "max_score": 2,
        "description": "开头判对体裁、两句给主旨、结尾收束；体裁红线在此扣。",
    },
]

_GAOKAO_BANDS_CONTINUOUS = [
    {
        "id": "band5",
        "name": "第五档",
        "min_score": 21,
        "max_score": 25,
        "description": "内容丰富合理、逻辑性强、续写完整、与原文融洽度高；词汇语法多样恰当，仅个别小错；衔接自然有效，结构清晰，意义连贯。",
    },
    {
        "id": "band4",
        "name": "第四档",
        "min_score": 16,
        "max_score": 20,
        "description": "内容比较丰富合理、比较有逻辑性、续写比较完整、融洽度较高；词汇语法比较多样恰当，有些许错误但不影响理解；衔接比较有效，结构比较清晰。",
    },
    {
        "id": "band3",
        "name": "第三档",
        "min_score": 11,
        "max_score": 15,
        "description": "内容基本合理、有一定逻辑性、续写基本完整、与原文相关；词汇语法较简单，有一些错误但基本不影响理解；衔接基本有效，结构基本清晰。",
    },
    {
        "id": "band2",
        "name": "第二档",
        "min_score": 6,
        "max_score": 10,
        "description": "内容或逻辑有较大问题，续写不够完整，与原文有一定程度脱节；词汇有限，语法单调，错误较多，影响理解；连贯性差。",
    },
    {
        "id": "band1",
        "name": "第一档",
        "min_score": 1,
        "max_score": 5,
        "description": "内容或逻辑有较多重大问题，续写不完整或与原文基本脱节；词汇语法极为有限，错误很多，严重影响理解；几乎没有衔接。",
    },
    {
        "id": "band0",
        "name": "零分档",
        "min_score": 0,
        "max_score": 0,
        "description": "未作答；内容太少或无法看清；全部抄自原文，或与题目完全无关。",
    },
]

_GAOKAO_BANDS_APPLIED = [
    {
        "id": "band5",
        "name": "第五档",
        "min_score": 13,
        "max_score": 15,
        "description": "覆盖全部内容要点，观点明确；词汇语法准确、多样、得体，仅个别小错；衔接自然，格式规范，完全达到交际目的。",
    },
    {
        "id": "band4",
        "name": "第四档",
        "min_score": 10,
        "max_score": 12,
        "description": "覆盖大部分内容要点；词汇语法比较准确、多样，有少量错误但不影响理解；衔接比较自然，基本达到交际目的。",
    },
    {
        "id": "band3",
        "name": "第三档",
        "min_score": 7,
        "max_score": 9,
        "description": "覆盖主要内容要点；词汇语法较简单，有一些错误但基本不影响理解；衔接基本有效，基本完成交际任务。",
    },
    {
        "id": "band2",
        "name": "第二档",
        "min_score": 4,
        "max_score": 6,
        "description": "遗漏部分内容要点；词汇有限，语法单调，错误较多，影响理解；衔接较差，交际任务完成度低。",
    },
    {
        "id": "band1",
        "name": "第一档",
        "min_score": 1,
        "max_score": 3,
        "description": "遗漏较多内容要点或偏离题意；词汇语法极为有限，错误很多，严重影响理解；几乎没有衔接。",
    },
    {
        "id": "band0",
        "name": "零分档",
        "min_score": 0,
        "max_score": 0,
        "description": "未作答；内容太少或无法看清；全部抄自原文，或与题目完全无关。",
    },
]

# ---------------------------------------------------------------------------
# 6+1 Traits 评分标准（七维加权，折算到 25 / 15 分制）
# ---------------------------------------------------------------------------

_TRAITS_DIMENSIONS = [
    {
        "id": "ideas",
        "name": "思想与内容",
        "english_name": "Ideas",
        "description": "中心思想是否明确，观点是否聚焦，细节是否具体可信并支撑主题。",
        "anchors": {
            "full": "中心明确且富有洞察，细节充分、具体、可信，始终围绕主题展开。",
            "mid": "中心基本明确，细节足够但不总是具体，偶有偏离主题。",
            "low": "中心模糊，细节零散或空泛，大量内容与主题无关。",
        },
    },
    {
        "id": "organization",
        "name": "组织结构",
        "english_name": "Organization",
        "description": "结构是否完整，段落安排与过渡是否清晰自然，开头结尾是否有效。",
        "anchors": {
            "full": "结构完整，段落安排有逻辑，过渡自然，开头吸引人、结尾有力。",
            "mid": "结构基本完整，有分段但过渡生硬，开头结尾较普通。",
            "low": "结构混乱，段落随意或缺失，缺少过渡，读者难以跟随。",
        },
    },
    {
        "id": "voice",
        "name": "作者声音",
        "english_name": "Voice",
        "description": "写作目的是否清楚，语气是否与读者、场合和文体匹配，是否展现个人风格与真诚。",
        "anchors": {
            "full": "目的清楚，语气与读者和文体高度匹配，声音真诚独特，能感染读者。",
            "mid": "目的基本清楚，语气大体合适，偶有不够得体或缺乏个性之处。",
            "low": "目的不清，语气与场合不匹配，读来像套话或与作者无关。",
        },
    },
    {
        "id": "word_choice",
        "name": "词语选择",
        "english_name": "Word Choice",
        "description": "用词是否准确、生动、丰富，是否能使用搭配与高级词汇避免重复。",
        "anchors": {
            "full": "用词精准生动，搭配自然，词汇丰富，能使用地道的词块表达。",
            "mid": "用词基本准确，有少量重复或搭配不当，词汇较普通。",
            "low": "用词频繁错误或极其有限，重复严重，影响表达。",
        },
    },
    {
        "id": "sentence_fluency",
        "name": "句子流畅度",
        "english_name": "Sentence Fluency",
        "description": "句子结构是否正确、多样、节奏自然，长短句搭配是否得当。",
        "anchors": {
            "full": "句式多样且自然，长短句错落有致，读来流畅有节奏。",
            "mid": "句式有一定变化，个别句子冗长、生硬或结构重复。",
            "low": "句子结构单调或频繁出错，读来磕绊、难以理解。",
        },
    },
    {
        "id": "conventions",
        "name": "语言规范",
        "english_name": "Conventions",
        "description": "拼写、标点、大小写、语法与用法是否正确，是否影响可读性。",
        "anchors": {
            "full": "拼写、标点、语法基本无误，偶尔的小错不影响阅读。",
            "mid": "有明显但不密集的错误，读者仍能顺畅理解。",
            "low": "错误频繁，严重影响可读性与理解。",
        },
    },
    {
        "id": "presentation",
        "name": "呈现与格式",
        "english_name": "Presentation",
        "description": "卷面与文本呈现是否清晰易读：书写工整度、字母与词间距、涂改、版式与格式。无图片时按文本排版与可读性判断。",
        "anchors": {
            "full": "呈现清晰整洁，书写工整或排版规范，间距得当，几乎没有涂改。",
            "mid": "整体可读，书写或排版有少量不整齐之处，涂改不多。",
            "low": "呈现潦草或排版混乱，涂改明显，阅读费力。",
        },
    },
]

# 各维度权重（读后续写满分 25 / 小作文满分 15）
_TRAITS_WEIGHTS_CONTINUOUS = {
    "ideas": 5,
    "organization": 4,
    "voice": 3,
    "word_choice": 3,
    "sentence_fluency": 4,
    "conventions": 3,
    "presentation": 3,
}

_TRAITS_WEIGHTS_APPLIED = {
    "ideas": 3,
    "organization": 2,
    "voice": 2,
    "word_choice": 2,
    "sentence_fluency": 2,
    "conventions": 2,
    "presentation": 2,
}

_TRAITS_BANDS_CONTINUOUS = [
    {"id": "exemplary", "name": "优秀", "min_score": 21, "max_score": 25, "description": "七个维度整体表现优秀，内容、语言与呈现均达到高水平。"},
    {"id": "strong", "name": "良好", "min_score": 16, "max_score": 20, "description": "整体表现良好，部分维度突出，个别维度仍有提升空间。"},
    {"id": "developing", "name": "合格", "min_score": 11, "max_score": 15, "description": "基本达到要求，维度表现不均衡，需要针对性改进。"},
    {"id": "emerging", "name": "待提高", "min_score": 6, "max_score": 10, "description": "多个维度存在明显不足，需要系统训练。"},
    {"id": "beginning", "name": "起步", "min_score": 1, "max_score": 5, "description": "整体处于起步阶段，建议从句子与基础规范入手。"},
    {"id": "blank", "name": "零分档", "min_score": 0, "max_score": 0, "description": "未作答；内容太少或无法看清；全部抄自原文，或与题目完全无关。"},
]

_TRAITS_BANDS_APPLIED = [
    {"id": "exemplary", "name": "优秀", "min_score": 13, "max_score": 15, "description": "七个维度整体表现优秀，内容、语言与呈现均达到高水平。"},
    {"id": "strong", "name": "良好", "min_score": 10, "max_score": 12, "description": "整体表现良好，部分维度突出，个别维度仍有提升空间。"},
    {"id": "developing", "name": "合格", "min_score": 7, "max_score": 9, "description": "基本达到要求，维度表现不均衡，需要针对性改进。"},
    {"id": "emerging", "name": "待提高", "min_score": 4, "max_score": 6, "description": "多个维度存在明显不足，需要系统训练。"},
    {"id": "beginning", "name": "起步", "min_score": 1, "max_score": 3, "description": "整体处于起步阶段，建议从句子与基础规范入手。"},
    {"id": "blank", "name": "零分档", "min_score": 0, "max_score": 0, "description": "未作答；内容太少或无法看清；全部抄自原文，或与题目完全无关。"},
]

# ---------------------------------------------------------------------------
# 配置生成
# ---------------------------------------------------------------------------

_GAOKAO = {
    "id": RUBRIC_GAOKAO,
    "name": "高考常规评分标准",
    "short_name": "高考",
    "description": "按高考英语作文五档制评分：读后续写满分 25 分、小作文满分 15 分，关注内容、语言与篇章结构。",
}

_TRAITS = {
    "id": RUBRIC_TRAITS,
    "name": "国际 6+1 Traits 评分标准",
    "short_name": "6+1 Traits",
    "description": "从 Ideas、Organization、Voice、Word Choice、Sentence Fluency、Conventions 六个核心维度加 Presentation 呈现维度分析，七维加权计分：读后续写满分 25 分、小作文满分 15 分。",
}


def _gaokao_variant(essay_type: str) -> dict:
    if essay_type == "读后续写":
        return {
            "max_score": 25,
            "dimensions": _GAOKAO_CONTINUOUS_DIMENSIONS,
            "bands": _GAOKAO_BANDS_CONTINUOUS,
            "score_hint": "满分 25 分，五档制：21–25 / 16–20 / 11–15 / 6–10 / 1–5 / 0。",
        }
    if essay_type == "小作文":
        return {
            "max_score": 15,
            "dimensions": _GAOKAO_APPLIED_DIMENSIONS,
            "bands": _GAOKAO_BANDS_APPLIED,
            "score_hint": "满分 15 分，五档制：13–15 / 10–12 / 7–9 / 4–6 / 1–3 / 0。",
        }
    # 通用：默认按读后续写的 25 分维度，保证接口完整
    return {
        "max_score": 25,
        "dimensions": _GAOKAO_CONTINUOUS_DIMENSIONS,
        "bands": _GAOKAO_BANDS_CONTINUOUS,
        "score_hint": "满分 25 分，五档制：21–25 / 16–20 / 11–15 / 6–10 / 1–5 / 0。",
    }


def _traits_variant(essay_type: str) -> dict:
    if essay_type == "小作文":
        weights = _TRAITS_WEIGHTS_APPLIED
        max_score = 15
        bands = _TRAITS_BANDS_APPLIED
        hint = "满分 15 分：七个维度按权重合计；档位 13–15 / 10–12 / 7–9 / 4–6 / 1–3 / 0。"
    else:
        weights = _TRAITS_WEIGHTS_CONTINUOUS
        max_score = 25
        bands = _TRAITS_BANDS_CONTINUOUS
        hint = "满分 25 分：七个维度按权重合计；档位 21–25 / 16–20 / 11–15 / 6–10 / 1–5 / 0。"

    dimensions = []
    for dim in _TRAITS_DIMENSIONS:
        item = copy.deepcopy(dim)
        item["min_score"] = 0
        item["max_score"] = weights[dim["id"]]
        dimensions.append(item)

    return {
        "max_score": max_score,
        "dimensions": dimensions,
        "bands": bands,
        "score_hint": hint,
    }


def normalize_essay_type(value: str) -> str:
    """作文类型规范化；未知值抛 ValueError。"""
    text = str(value or "").strip()
    mapping = {
        "读后续写": "读后续写",
        "续写": "读后续写",
        "continuous": "读后续写",
        "continuous_writing": "读后续写",
        "小作文": "小作文",
        "应用文": "小作文",
        "applied": "小作文",
        "applied_writing": "小作文",
        "通用": "通用",
        "general": "通用",
    }
    key = mapping.get(text.lower()) or mapping.get(text)
    if not key:
        raise ValueError(f"不支持的作文类型：{value!r}")
    return key


def get_rubric(rubric_id: str) -> dict:
    """返回指定评分标准的完整配置（深拷贝）。"""
    key = str(rubric_id or "").strip().lower()
    if key not in VALID_RUBRICS:
        raise ValueError(f"不支持的评分标准：{rubric_id!r}")
    if key == RUBRIC_GAOKAO:
        return copy.deepcopy(_GAOKAO)
    return copy.deepcopy(_TRAITS)


def get_rubric_config(rubric_id: str, essay_type: str = "通用") -> dict:
    """返回带满分、维度与档位的评分标准配置。"""
    key = str(rubric_id or "").strip().lower()
    if key not in VALID_RUBRICS:
        raise ValueError(f"不支持的评分标准：{rubric_id!r}")
    essay_type = normalize_essay_type(essay_type) if essay_type else "通用"

    if key == RUBRIC_GAOKAO:
        variant = _gaokao_variant(essay_type)
        return {
            "id": RUBRIC_GAOKAO,
            "name": _GAOKAO["name"],
            "short_name": _GAOKAO["short_name"],
            "description": _GAOKAO["description"],
            "max_score": variant["max_score"],
            "score_hint": variant["score_hint"],
            "dimensions": copy.deepcopy(variant["dimensions"]),
            "bands": copy.deepcopy(variant["bands"]),
        }

    variant = _traits_variant(essay_type)
    return {
        "id": RUBRIC_TRAITS,
        "name": _TRAITS["name"],
        "short_name": _TRAITS["short_name"],
        "description": _TRAITS["description"],
        "max_score": variant["max_score"],
        "score_hint": variant["score_hint"],
        "dimensions": copy.deepcopy(variant["dimensions"]),
        "bands": copy.deepcopy(variant["bands"]),
    }


def _public_dimension(dim: dict) -> dict:
    return {
        "id": dim["id"],
        "name": dim["name"],
        "english_name": dim["english_name"],
        "description": dim["description"],
        "max_score": dim.get("max_score"),
    }


def public_rubrics() -> list[dict]:
    """提供给 GET /api/config 的评分标准列表。"""
    result = []
    for rubric_id in VALID_RUBRICS:
        max_by_type = {}
        for essay_type in ("读后续写", "小作文", "通用"):
            max_by_type[essay_type] = get_rubric_config(rubric_id, essay_type)["max_score"]
        base = get_rubric(rubric_id)
        if rubric_id == RUBRIC_GAOKAO:
            dims = copy.deepcopy(_GAOKAO_CONTINUOUS_DIMENSIONS)
        else:
            dims = copy.deepcopy(_TRAITS_DIMENSIONS)
        entry = {
            "id": base["id"],
            "name": base["name"],
            "short_name": base["short_name"],
            "description": base["description"],
            "max_score_by_type": max_by_type,
            "dimensions": [_public_dimension(dim) for dim in dims],
        }
        if rubric_id == RUBRIC_GAOKAO:
            # 小作文按题型有两张维度表：交际型（表 A）与思辨型（表 B），前端需要都能看到
            entry["variants_by_type"] = {
                "小作文": [
                    {
                        "id": "communicative",
                        "name": "交际型（邀请／告知／建议／申请／通知）",
                        "max_score": 15,
                        "dimensions": [
                            _public_dimension(dim) for dim in _GAOKAO_APPLIED_DIMENSIONS
                        ],
                    },
                    {
                        "id": "argumentative",
                        "name": "思辨型（说理／评析／建言／投稿）",
                        "max_score": 15,
                        "dimensions": [
                            _public_dimension(dim) for dim in _GAOKAO_APPLIED_ARGUMENTATIVE_DIMENSIONS
                        ],
                    },
                ]
            }
        result.append(entry)
    return result


# ---------------------------------------------------------------------------
# 提示词生成
# ---------------------------------------------------------------------------


def _gaokao_prompt(config: dict) -> str:
    lines = [
        "# 评分标准：高考英语作文五档制",
        f"评分类型：{config['name']}；{config['score_hint']}",
        "",
        "## 评分维度与分值",
    ]
    for dim in config["dimensions"]:
        lines.append(
            f"- {dim['name']}（{dim['english_name']}，满分 {dim['max_score']} 分）：{dim['description']}"
        )
    lines.append("")
    lines.append("## 五档描述")
    for band in config["bands"]:
        lines.append(
            f"- {band['name']}（{band['min_score']}–{band['max_score']} 分）：{band['description']}"
        )
    lines.extend(
        [
            "",
            "## 打分规则",
            "1. 先判断是否达到第三档（及格线），再落入具体档位，最后在档内微调给出整数总分。",
            "2. 各维度得分之和必须等于 content_score（作文内容得分）；维度分与档位必须互相印证。维度分只用于内部定档，不要输出。",
            "3. 词数不足、偏题、抄袭、明显未完成等情况按高考阅卷惯例扣分或降档，并在报告中说明依据。",
            "4. 只依据学生实际写出的内容打分，不得虚构题目或原文中没有的信息。",
            "5. 引用原文中的具体词句作为证据，避免空泛评价。",
        ]
    )
    return "\n".join(lines)


def _traits_prompt(config: dict) -> str:
    lines = [
        "# 评分标准：国际 6+1 Traits 写作评价（七维加权）",
        f"评分类型：{config['name']}；{config['score_hint']}",
        "",
        "## 七个评分维度与分值",
        "每个维度按其分值给出整数分（0 到该维度满分），七个维度得分之和等于 content_score（作文内容得分）。"
        "维度分只用于你在心里定档，不要输出维度分或维度评分表。",
    ]
    for dim in config["dimensions"]:
        lines.append("")
        lines.append(f"### {dim['name']}（{dim['english_name']}，满分 {dim['max_score']} 分）")
        lines.append(dim["description"])
        anchors = dim.get("anchors") or {}
        if anchors.get("full"):
            lines.append(f"- 满分表现：{anchors['full']}")
        if anchors.get("mid"):
            lines.append(f"- 中等表现：{anchors['mid']}")
        if anchors.get("low"):
            lines.append(f"- 偏低表现：{anchors['low']}")
    lines.append("")
    lines.append("## 总分档位")
    for band in config["bands"]:
        lines.append(
            f"- {band['name']}（{band['min_score']}–{band['max_score']} 分）：{band['description']}"
        )
    lines.extend(
        [
            "",
            "## 打分规则",
            "1. 每个维度独立给分，不得超过该维度满分；七维得分之和必须等于 content_score，并落在上述档位区间内。",
            "2. 先按各维度的满分/中等/偏低锚点定位，再在相邻整数间微调，不出现小数。",
            "3. Presentation 维度：有手写图片时结合 OCR 书写评估；纯文本时按文本排版、分段与可读性评估。"
            "不得把最终 PDF 排版当作学生表现。",
            "4. 定档依据要落到原文：在 overall_comment 里用 1–2 处具体词句或位置说明判断依据，避免只给结论。",
            "5. 即使拼写或语法错误较多，也要先肯定内容与声音中的可取之处，再指出改进方向。",
        ]
    )
    return "\n".join(lines)


def build_rubric_prompt(rubric_id: str, essay_type: str = "通用", scoring_enabled: bool = True) -> str:
    """构造注入 AI 的评分标准说明。"""
    config = get_rubric_config(rubric_id, essay_type)
    if config["id"] == RUBRIC_GAOKAO:
        prompt = _gaokao_prompt(config)
    else:
        prompt = _traits_prompt(config)

    if not scoring_enabled:
        prompt += (
            "\n\n## 关闭 AI 评分\n"
            "本次批改关闭了 AI 数字评分：不要给出总分、档位、维度分数或任何数字评分，"
            "只需围绕内容、语言、结构与呈现给出具体、可操作的发展性反馈。"
            "所有分数字段必须返回 null 或省略，档位返回“未评分”。"
        )
    return prompt
