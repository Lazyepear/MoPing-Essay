# -*- coding: utf-8 -*-
"""离线冒烟测试：不访问真实 AI，用假响应验证 API、渲染与安全边界。

运行：python tests/smoke_test.py
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import zipfile
from urllib.parse import quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from essay_grader.text_utils import enforce_openings
from essay_grader import ai_client, create_app, report, rubrics  # noqa: E402
from essay_grader.text_utils import name_from_filename  # noqa: E402

PASSED = 0
FAILED = 0


def check(name: str, ok: bool, detail=None) -> None:
    global PASSED, FAILED
    if ok:
        PASSED += 1
        print(f"PASS {name}")
    else:
        FAILED += 1
        print(f"FAIL {name} :: {detail}")


FAKE_REPORT = {
    "content_score": 20,
    "max_score": 25,
    "band": "第四档",
    "overall_comment": "内容完整，语言基本准确，个别搭配与拼写需要修正。全文 118 词，书写 7.8/10。",
    "plot_summary": "第一段写主人公听到消息后赶到泳池，第二段写他在鼓励下完成最后一趟。",
    "plot_judgement": "【真实性】真实，人物行为符合原文设定；【贴合主题】贴合，结尾落在坚持与亲情上。",
    "pacing_note": "第二段冲刺部分推进过快，可以补一句动作细节。",
    "sentence_pattern": {
        "pattern": "Not until + 时间状语 + 助动词 + 主语 + 谓语",
        "meaning": "把时间强调放在句首，收束更有力",
        "example": "Not until the last lap did he realize how far he had come.",
        "usage": "用在结尾点题处",
    },
    "handwriting_adjustment": 1,
    "handwriting_note": "书写工整，字母饱满，词距合理。",
    "errors": [
        {"original": "He go to the pool", "corrected": "He goes to the pool", "type": "grammar", "explanation": "第三人称单数。"},
        {"original": "very happy", "corrected": "delighted", "type": "vocabulary", "explanation": "用词更精准。"},
    ],
    "sentence_polish": [
        {"original": "I swim very fast.", "polished": "I swam with all my strength.", "note": "时态与表达。"}
    ],
    "polished_essay": "SPLASH! I swam with all my strength...\n\nIt was then that I heard the claps.",
    "corpus": [
        {"expression": "be on the verge of", "meaning": "即将……", "usage": "be on the verge of tears"},
        {"expression": "with all one's strength", "meaning": "用尽全力", "usage": "dash toward the wall with all her strength"},
        {"expression": "dawn on sb.", "meaning": "使某人逐渐明白", "usage": "It dawned on me that persistence matters."},
    ],
    "teacher_note": "叙事完整，需加强时态与搭配。",
}

FAKE_TEACHER = """## 一、本次作文类型

- **作文类型**：读后续写
- **批改模型**：deepseek · deepseek-v4-pro
- **满分 / 评分档位**：25 分 · 五档制
- **题目或前文材料**：游泳选手被奶奶鼓励。
- **写作要求**：续写两段，不得修改开头语。
- **评分标准与重点批改维度要点**：内容、语言、衔接。

## 二、学生常犯错误

### （一）语法错误

#### 时态错误（1 人：张三）

| 学生姓名 | 典型错句 | 修改建议 | 简要说明 |
|---|---|---|---|
| 张三 | He go to the pool | 改为 He goes to the pool | 第三人称单数。 |

### （二）拼写错误

无

### （三）衔接不当

无

### （四）书写欠佳（书写平均分低于 5 分）

无

### （五）其他错误

无

### 高频错误总结与课堂讲评建议

1. 时态与主谓一致需要专项训练。
"""


FAKE_CORPUS = [
    {"expression": "spare no effort", "meaning": "不遗余力", "usage": "She spared no effort to catch up in the final lap."},
    {"expression": "take hold of sb.", "meaning": "攫住某人", "usage": "A wave of exhaustion took hold of me after the first lap."},
    {"expression": "on the verge of", "meaning": "濒临", "usage": "I was on the verge of giving up when I heard the cheers."},
    {"expression": "push oneself to the limit", "meaning": "把自己逼到极限", "usage": "He pushed himself to the limit in the last fifty metres."},
    {"expression": "give in to", "meaning": "屈服于", "usage": "She refused to give in to tiredness and kept swimming."},
    {"expression": "burst into cheers", "meaning": "爆发出欢呼", "usage": "The crowd burst into cheers as she touched the wall."},
    {"expression": "dawn on sb.", "meaning": "使某人明白", "usage": "It dawned on me that persistence matters more than talent."},
    {"expression": "close the gap", "meaning": "缩小差距", "usage": "The opponents closed the gap inch by inch."},
    {"expression": "a surge of strength", "meaning": "一股力量", "usage": "Hearing her name, she felt a surge of strength."},
    {"expression": "linger in one's mind", "meaning": "萦绕心头", "usage": "Her grandmother's words lingered in her mind."},
    {"expression": "dig deep", "meaning": "咬牙坚持", "usage": "She dug deep in the final stretch of the race."},
    {"expression": "leave nothing in the tank", "meaning": "拼尽全力", "usage": "He left nothing in the tank and finished first."},
]


FAKE_INNOVATIVE = {
    "content_score": 11,
    "handwriting_adjustment": 0,
    "handwriting_note": "",
    "level": "主力层",
    "sheet": {
        "focus": "语气得体、心中有读者",
        "dimensions": [
            {"name": "内容要点与立场", "requirement": "目的、要点、文化立场", "max": 5, "score": 3,
             "reason": "活动时间地点漏写，如 I very like it 之后直接跳到感受。"},
            {"name": "语气与读者意识", "requirement": "对谁说话、语气是否得体", "max": 3, "score": 2,
             "reason": "通篇 must 像下通牒，少了邀请的温度。", "focus": True},
            {"name": "语言准确与丰富度", "requirement": "词汇与语法准确自然", "max": 4, "score": 3,
             "reason": "I very like it 属硬译，其余句子准确。"},
            {"name": "段落顺序与衔接", "requirement": "主次清楚、过渡自然", "max": 3, "score": 3,
             "reason": "三段功能清楚，First / Then 顺序自然。"},
        ],
        "handwriting_tip": "",
        "highlights": [
            {"quote": "do come and join us", "praise": "邀请口吻自然，没有命令腔。"},
            {"quote": "First / Then", "praise": "三段顺序清楚，读者一眼能跟上。"},
        ],
        "fixes_a": [
            {
                "original": "You must join us and must bring your photos.",
                "tag": "命令腔过重",
                "hint": "读者是同龄人，两个 must 连着下，哪一句真需要硬性要求？",
                "chunks": [
                    {"slot": "must join", "options": [{"text": "do come and join us", "label": "亲切"},
                                                       {"text": "we would love you to join us", "label": "更客气"}]},
                    {"slot": "must bring", "options": [{"text": "please bring", "label": "简洁"},
                                                       {"text": "bring along", "label": "更口语"}]},
                ],
            }
        ],
        "fixes_b": [
            {"original": "I very like it.", "tag": "副词误用", "explain": "very 不能直接修饰动词，要换成程度副词短语。",
             "fix": "I like it very much.", "fix_mode": "rewrite"},
            {"original": "He go to the pool yesterday.", "tag": "时态", "explain": "yesterday 要求一般过去时，动词要变形。",
             "fix": "He went to the pool yesterday.", "fix_mode": "fill",
             "fix_blank": "He ____ to the pool yesterday."},
        ],
        "drill": {"stem": "用 do come and join us 造一句邀请同学参加读书会的句子。", "lines": 2},
        "ai_boundary": "你第二段提到可以加中文词，我判不了是否符合命题预期，请和老师或同桌确认。",
        "teacher_tags": ["时态混乱", "命令腔过重"],
        "teacher_verdict": "第四档 11/15 与四项得分核对一致",
        "teacher_alert": "无价值观偏差；该生属主力层，建议面批时重点点拨主体段时态与语气。",
        "review_targets": ["主谓一致与时态", "通知语气去命令腔"],
        "rewrite_task": {"target": "重写主体段（约 50 词）", "constraints": ["相邻两句不重复主语"]},
        "write_lines": 4,
    },
    "errors": [
        {"type": "语法", "original": "He go to the pool.", "corrected": "He went to the pool.", "explanation": "过去时"}
    ],
    "spelling_errors": [{"wrong": "freind", "right": "friend"}],
    "teacher_note": "时态与主谓一致",
}


def fake_chat_text(*args, **kwargs):
    system_prompt = kwargs.get("system_prompt") or ""
    # 技能原文里也会出现「学案」「JSON」等字样，这里用各提示词独有的标记分流
    if "老师学案" in system_prompt:
        return FAKE_TEACHER
    if "英语教研员" in system_prompt:
        return json.dumps({"corpus": FAKE_CORPUS}, ensure_ascii=False)
    if "手写图忠实转录" in system_prompt:
        return json.dumps(FAKE_INNOVATIVE, ensure_ascii=False)
    return json.dumps(FAKE_REPORT, ensure_ascii=False)


def fake_search_web(query, deepseek_api_key, count=8, timeout=None):
    return [
        {"title": "Advanced English collocations for sports writing", "url": "https://example.com/collocations",
         "summary": "Useful collocations include spare no effort, dig deep, close the gap, on the verge of.", "date": "", "authority": 3},
        {"title": "B2-C1 vocabulary: perseverance", "url": "https://example.com/perseverance",
         "summary": "Expressions such as take hold of, a surge of strength and leave nothing in the tank describe effort.", "date": "", "authority": 2},
    ]


def fake_vision_extract(image_bytes, deepseek_api_key, preset_name="", timeout=None):
    return {
        "student_name": "张三",
        "essay_content": "He go to the pool. It is very happy.",
        "uncertain_parts": [],
        "handwriting": {
            "slant": 8, "spacing": 8, "size": 7,
            "roundness": 8, "corrections": 8, "average": 7.8,
            "comment": "书写工整。",
        },
    }


ai_client.chat_text = fake_chat_text  # type: ignore[assignment]
ai_client.vision_extract = fake_vision_extract  # type: ignore[assignment]
ai_client.search_web = fake_search_web  # type: ignore[assignment]

app = create_app()
app.config.update(TESTING=True)
client = app.test_client()

# 测试产物写到临时目录，不污染真实的 res/ 输出目录
from essay_grader import config as _config  # noqa: E402
from essay_grader import pdf_gen as _pdf_gen  # noqa: E402

_SMOKE_OUTPUT_DIR = tempfile.mkdtemp(prefix="essay-smoke-res-")
_config.OUTPUT_DIR = _SMOKE_OUTPUT_DIR
_pdf_gen.OUTPUT_DIR = _SMOKE_OUTPUT_DIR


# ---------------------------------------------------------------- 基础接口
r = client.get("/api/health")
health = r.get_json()
check("health", r.status_code == 200 and health.get("status") == "ok", health)

r = client.get("/")
check("index", r.status_code == 200 and "墨评" in r.get_data(as_text=True), r.status_code)

r = client.get("/api/config")
cfg = r.get_json()
rids = {x["id"] for x in cfg["rubrics"]}
check("config rubrics", r.status_code == 200 and {"gaokao", "traits"} <= rids, rids)
gao = next(x for x in cfg["rubrics"] if x["id"] == "gaokao")
tra = next(x for x in cfg["rubrics"] if x["id"] == "traits")
check("gaokao max", gao["max_score_by_type"].get("读后续写") == 25 and gao["max_score_by_type"].get("小作文") == 15, gao["max_score_by_type"])
check("traits max", tra["max_score_by_type"] == {"读后续写": 25, "小作文": 15, "通用": 25} and len(tra["dimensions"]) == 7, (tra["max_score_by_type"], len(tra["dimensions"])))
check("providers", len(cfg["providers"]) == 10 and any(p["id"] == "local" and not p["needs_api_key"] for p in cfg["providers"]), len(cfg["providers"]))
# 小作文两张维度表（交际型 / 思辨型）都要暴露给前端
_variants = (gao.get("variants_by_type") or {}).get("小作文") or []
check(
    "applied dimension variants",
    len(_variants) == 2
    and [v.get("id") for v in _variants] == ["communicative", "argumentative"]
    and sum(d["max_score"] for d in _variants[0]["dimensions"]) == 15
    and sum(d["max_score"] for d in _variants[1]["dimensions"]) == 15,
    [v.get("id") for v in _variants],
)
# 技能详略层级：core 必须明显小于 full，且小上下文服务商自动降级
from essay_grader import skill_prompts as _skill_prompts  # noqa: E402

check(
    "skill level core smaller",
    len(_skill_prompts.skill_text("continuation", "core")) < len(_skill_prompts.skill_text("continuation", "full")),
    (len(_skill_prompts.skill_text("continuation", "core")), len(_skill_prompts.skill_text("continuation", "full"))),
)
check(
    "skill level resolve",
    _skill_prompts.resolve_level("mimo", "mimo-v2.6-pro") == "core"
    and _skill_prompts.resolve_level("deepseek", "deepseek-v4-pro") == "full",
    _skill_prompts.resolve_level("mimo", "mimo-v2.6-pro"),
)

# 自动更新检查：版本比较纯逻辑 + /api/update 只读缓存（不访问网络）
from essay_grader import updater as _updater  # noqa: E402

check(
    "updater version compare",
    _updater.is_newer("1.1", "1.0.9")
    and _updater.is_newer("v1.2.0", "1.1.0")
    and not _updater.is_newer("1.1.0", "1.1.0")
    and not _updater.is_newer("1.0.9", "1.1")
    and not _updater.is_newer("", "1.1.0")
    and _updater.is_newer("1.1.1-beta", "1.1.1-beta2") is False,
    None,
)
r = client.get("/api/update")
st = r.get_json()
check("update endpoint", r.status_code == 200 and st.get("current") == _config.APP_VERSION and isinstance(st.get("has_update"), bool), st)


def grade_payload(**overrides):
    payload = {
        "student_name": "张三", "essay_type": "读后续写", "rubric": "gaokao",
        "provider": "deepseek", "model": "deepseek-v4-pro", "api_key": "sk-test",
        "scoring_enabled": True, "save_pdf": True,
        "essay": "He go to the pool. It is very happy. " * 8,
    }
    payload.update(overrides)
    return payload


# ---------------------------------------------------------------- 文本批改
r = client.post("/api/grade", json=grade_payload())
d = r.get_json()
check("grade ok", r.status_code == 200 and d.get("success") is True, d.get("error"))
rep = d.get("report") or {}
check("grade split", rep.get("content_score") == 20 and rep.get("handwriting_adjustment") == 0, (rep.get("content_score"), rep.get("handwriting_adjustment")))
check("grade total", rep.get("total_score") == 20 and rep.get("max_score") == 25, rep.get("total_score"))
check("grade rubric", (d.get("rubric") or {}).get("max_score") == 25, d.get("rubric"))
check("grade pipeline", len(d.get("pipeline_steps") or []) >= 5, len(d.get("pipeline_steps") or []))

# ---------------------------------------------------------------- 创新模式
r = client.post("/api/grade", json=grade_payload(mode="innovative", essay_type="小作文", rubric="traits"))
di = r.get_json()
irep = di.get("report") or {}
check("innovative ok", r.status_code == 200 and di.get("mode") == "innovative", di.get("error"))
check("innovative forces gaokao", (di.get("rubric") or {}).get("id") == "gaokao", di.get("rubric"))
_isheet = irep.get("sheet") or {}
_imd = di.get("grading_markdown") or ""
check(
    "innovative sheet",
    "教师批注" in _imd
    and "整体评价与亮点" in _imd
    and "自查" not in _imd    and (_isheet.get("fixes_b") or [{}])[0].get("fix") == "I like it very much."
    and (_isheet.get("fixes_a") or [{}])[0].get("tag") == "命令腔过重"
    and _isheet.get("score") == 11
    and _isheet.get("level") == "主力层",
    _imd[:60],
)
check(
    "innovative no rewrite",
    irep.get("polished_essay") == "" and irep.get("sentence_polish") == [] and irep.get("corpus") == [],
    irep.get("polished_essay"),
)
check("innovative level", irep.get("level") == "主力层" and irep.get("total_score") == 11, (irep.get("level"), irep.get("total_score")))
check(
    "innovative ai boundary",
    _isheet.get("ai_boundary") == "你第二段提到可以加中文词，我判不了是否符合命题预期，请和老师或同桌确认。"
    and len(_isheet.get("teacher_tags") or []) == 2
    and "给 AI 挑刺" in _imd
    and "教师留存" in _imd,
    _isheet.get("ai_boundary"),
)
check(
    "innovative dimensions",
    len(_isheet.get("dimensions") or []) == 4
    and "高考评分对照表" in _imd
    and "审题与写作要求" in _imd
    and (_isheet.get("dimensions") or [{}])[1].get("focus") is True
    and (_isheet.get("dimensions") or [{}])[1].get("requirement") == "对谁说话、语气是否得体",
    _isheet.get("dimensions"),
)
check(
    "innovative highlights",
    len(_isheet.get("highlights") or []) == 2
    and "写得好的地方" in _imd
    and (_isheet.get("highlights") or [{}])[0].get("quote") == "do come and join us"
    and _isheet.get("focus") == "语气得体、心中有读者"
    and "2 分钟语境迁移小练" in _imd,
    (_isheet.get("highlights"), _isheet.get("focus")),
)
check(
    "innovative fix modes",
    [item.get("fix_mode") for item in _isheet.get("fixes_b") or []] == ["rewrite", "fill"]
    and "当场订正（填空）" in _imd
    and "I like it very much." in _imd  # 答案只出现在教师留存里
    and "硬伤订正参考答案" in _imd,
    [item.get("fix_mode") for item in _isheet.get("fixes_b") or []],
)
check(
    "innovative fixed dimensions",
    [(item.get("name"), item.get("max")) for item in _isheet.get("dimensions") or []]
    == [("内容要点与立场", 5), ("语气与读者意识", 3), ("语言准确与丰富度", 4), ("段落顺序与衔接", 3)],
    [(item.get("name"), item.get("max")) for item in _isheet.get("dimensions") or []],
)
check("innovative write lines", _isheet.get("write_lines") == 4, _isheet.get("write_lines"))
# 精批单按双面两页 A4 排版
_ipdf = di.get("pdf_path")
if _ipdf:
    from pypdf import PdfReader

    _ipages = len(PdfReader(os.path.join(_SMOKE_OUTPUT_DIR, _ipdf)).pages)
    check("innovative pdf 2 pages", _ipages == 2, _ipages)

# 超长内容：自动分级收紧排版、压缩文案后仍要守住双面两页
from pypdf import PdfReader  # noqa: E402

_long = json.loads(json.dumps(FAKE_INNOVATIVE))
_long_text = "The old notebook lay open on the desk, and I could still see the handwriting. " * 5
_long_sheet = _long["sheet"]
for _item in _long_sheet["dimensions"]:
    _item["reason"] = _long_text
for _item in _long_sheet["highlights"]:
    _item["quote"] = _long_text[:80]
    _item["praise"] = _long_text
for _item in _long_sheet["fixes_a"] + _long_sheet["fixes_b"]:
    _item["original"] = _long_text
    if "hint" in _item:
        _item["hint"] = _long_text
    if "explain" in _item:
        _item["explain"] = _long_text
    if "fix" in _item:
        _item["fix"] = _long_text
_long_sheet["drill"]["stem"] = _long_text
_long_sheet["ai_boundary"] = _long_text
_long_sheet["rewrite_task"]["target"] = _long_text
_long_sheet["rewrite_task"]["constraints"] = [_long_text] * 3
_long_sheet["teacher_verdict"] = _long_text
_long_sheet["teacher_alert"] = _long_text
_long_rc = rubrics.get_rubric_config("gaokao", "小作文")
_long_rep = report.normalize_innovative(_long, _long_rc, essay_type="小作文")
_long_md = report.render_markdown(
    _long_rep, student_name="超长", essay_type="小作文", rubric_config=_long_rc, word_count=120
)
_long_abs, _long_rel = _pdf_gen.save_report_pdf(
    _long_md, "超长", "小作文", rubric_name=_long_rc["name"], innovative=True, sheet=_long_rep["sheet"]
)
check("long content 2 pages", len(PdfReader(_long_abs).pages) == 2, _long_rel)
# 压缩只作用于 PDF：_trim_sheet 不能改写原始数据（前端与 Markdown 仍显示完整内容）
_before = json.dumps(_long_rep["sheet"], ensure_ascii=False, sort_keys=True)
_trimmed = _pdf_gen._trim_sheet(_long_rep["sheet"], 3)
check(
    "trim does not mutate",
    json.dumps(_long_rep["sheet"], ensure_ascii=False, sort_keys=True) == _before
    and len(_trimmed["ai_boundary"]) < len(_long_rep["sheet"]["ai_boundary"]),
    _trimmed["ai_boundary"][:40],
)
# 旧层级名要收敛到三条水平轨道
_level_raw = json.loads(json.dumps(FAKE_INNOVATIVE))
_level_raw["level"] = "拔尖层"
_level_rep = report.normalize_innovative(_level_raw, rubrics.get_rubric_config("gaokao", "小作文"), essay_type="小作文")
check("innovative level alias", _level_rep.get("level") == "高阶拔尖", _level_rep.get("level"))
# 0.5 步长：2.5 + 3.5 + 5 + 3 = 14
_half_raw = json.loads(json.dumps(FAKE_INNOVATIVE))
_half_raw["sheet"]["dimensions"][0]["score"] = 5
_half_raw["sheet"]["dimensions"][1]["score"] = 2.5
_half_raw["sheet"]["dimensions"][2]["score"] = 3.5
_half_rep = report.normalize_innovative(_half_raw, rubrics.get_rubric_config("gaokao", "小作文"), essay_type="小作文")
check("innovative half score", _half_rep.get("content_score") == 14, _half_rep.get("content_score"))
# 填空练习没给填空句时退回整句改写，不能印一条没法做的练习
_fill_raw = json.loads(json.dumps(FAKE_INNOVATIVE))
_fill_raw["sheet"]["fixes_b"][1].pop("fix_blank", None)
_fill_rep = report.normalize_innovative(_fill_raw, rubrics.get_rubric_config("gaokao", "小作文"), essay_type="小作文")
check(
    "innovative fill fallback",
    (_fill_rep.get("sheet") or {}).get("fixes_b", [{}, {}])[1].get("fix_mode") == "rewrite",
    (_fill_rep.get("sheet") or {}).get("fixes_b"),
)
# 评分项满分合计等于试卷满分时以 Σ 为准；漏项（合计对不上）则保留模型给的分
_dim_raw = json.loads(json.dumps(FAKE_INNOVATIVE))
_dim_raw["content_score"] = 9
_dim_rep = report.normalize_innovative(_dim_raw, rubrics.get_rubric_config("gaokao", "小作文"), essay_type="小作文")
check("innovative dimension sum", _dim_rep.get("content_score") == 11 and _dim_rep.get("total_score") == 11, _dim_rep.get("content_score"))
_dim_bad = json.loads(json.dumps(FAKE_INNOVATIVE))
_dim_bad["content_score"] = 9
_dim_bad["sheet"]["dimensions"] = _dim_bad["sheet"]["dimensions"][:2]
_dim_bad_rep = report.normalize_innovative(_dim_bad, rubrics.get_rubric_config("gaokao", "小作文"), essay_type="小作文")
check("innovative dimension fallback", _dim_bad_rep.get("content_score") == 9, _dim_bad_rep.get("content_score"))
check("innovative stats", len(irep.get("errors") or []) == 1 and irep.get("teacher_note") == "时态与主谓一致", irep.get("errors"))
r = client.post("/api/grade", json=grade_payload(mode="fast"))
check("innovative bad mode", r.status_code == 400, r.status_code)
# 创新模式只保留小作文：读后续写必须拒绝
r = client.post("/api/grade", json=grade_payload(mode="innovative", essay_type="读后续写"))
check("innovative rejected for continuation", r.status_code == 400 and "小作文" in (r.get_json().get("error") or ""), r.get_json())

md = d.get("grading_markdown") or ""
check("md score table", "作文内容得分" in md and "书写加分/扣分" in md and "总分 = 作文内容得分" in md, md[:120])
check(
    "md plot block",
    "情节梗概" in md and "情节判断" in md and "叙述节奏（只作反馈，不计入评分）" in md,
    md[:200],
)
check("md sentence pattern", "高分句式" in md and "Not until" in md, md[-400:])
check("md no handwriting table", "书写评估" not in md, "found 书写评估")
check("md no dimension table", "评分维度" not in md, "found 评分维度")
_bolded = report._bold_new_words(
    "We must spare no effort here.",
    [{"expression": "spare no effort", "meaning": "不遗余力"}],
)
check("polished bold fallback", "**spare no effort**（不遗余力）" in _bolded, _bolded)
check("polished keeps existing bold", "**dawn on me**（使我明白）" in report._bold_new_words(
    "It **dawn on me**（使我明白） that practice matters.", []), "existing bold lost")
check(
    "openings enforced",
    enforce_openings(
        "SPLASH! I propelled myself through the water. It was then that I heard the claps and cheers around me. I won.",
        ["SPLASH! I swam harder than I had ever swum before.", "It was then that I heard the claps and cheers around me."],
    ).startswith("SPLASH! I swam harder than I had ever swum before."),
    "opening not restored",
)
check("md corpus list", "- **" in md and "on the verge of" in md, "corpus missing")
check("md no original appendix", "附：识别/输入原文" not in md, "appendix still present")
check("corpus >= 10", len(rep.get("corpus") or []) >= 10, len(rep.get("corpus") or []))
check("pipeline corpus step", any(step.get("name") == "语料检索" for step in d.get("pipeline_steps") or []), [s.get("name") for s in d.get("pipeline_steps") or []])
check("md sections", all(x in md for x in ["整体评价", "具体错误清单", "逐句精修", "润色后全文", "语料积累"]), md[:200])
check("md errors no table", "| 原文 | 修改 |" not in md, "error table still present")

pdf_path = d.get("pdf_path")
abs_pdf = os.path.join(_SMOKE_OUTPUT_DIR, pdf_path) if pdf_path else ""
check("pdf created", bool(pdf_path) and os.path.exists(abs_pdf), pdf_path)


# ---------------------------------------------------------------- 6+1 Traits
r = client.post("/api/grade", json=grade_payload(rubric="traits", essay_type="小作文"))
d2 = r.get_json()
check("traits grade", r.status_code == 200 and d2.get("success") is True, d2.get("error"))
check("traits max 15", (d2.get("rubric") or {}).get("max_score") == 15, d2.get("rubric"))

# ---------------------------------------------------------------- 关闭评分
r = client.post("/api/grade", json=grade_payload(scoring_enabled=False, student_name="李四"))
d3 = r.get_json()
rep3 = d3.get("report") or {}
check("scoring off", r.status_code == 200 and rep3.get("total_score") is None and rep3.get("band") == "未评分", (rep3.get("total_score"), rep3.get("band")))

# ---------------------------------------------------------------- 文件名取名
check("filename 3段", name_from_filename("22_李宛芸_2024001(1).jpg") == "李宛芸", name_from_filename("22_李宛芸_2024001(1).jpg"))
check("filename 2段", name_from_filename("王小明_2024001.png") == "王小明")
check("filename 纯数字", name_from_filename("2024001.png") == "")
check("filename 相机默认", name_from_filename("IMG_0001.jpg") == "")

# ---------------------------------------------------------------- 图片批改
img_payload = grade_payload(student_name="", essay="")
img_payload.pop("essay")
img_payload["filename"] = "22_李宛芸_2024001.jpg"
img_payload["image"] = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
r = client.post("/api/grade", json=img_payload)
d4 = r.get_json()
check("image grade", r.status_code == 200 and d4.get("success") is True, d4.get("error"))
check("image name from filename", d4.get("student_name") == "李宛芸", d4.get("student_name"))
check("image handwriting", (d4.get("handwriting") or {}).get("average") == 7.8, d4.get("handwriting"))
# 卷面五维写进评分表；平均分 7.8 在 7.5–8.5 之间，不加减分
_img_md = d4.get("grading_markdown") or ""
check(
    "handwriting in score table",
    "卷面评估（衡水体）" in _img_md
    and "倾斜度" in _img_md and "卷面涂改" in _img_md
    and (d4.get("report") or {}).get("handwriting_adjustment") == 0,
    _img_md[:200],
)

# 卷面加减分规则：< 7.5 扣 2，> 8.5 加 2，其余 0；无手写信息不参与
from essay_grader.config import handwriting_adjustment_for as _hw_rule  # noqa: E402

check(
    "handwriting rule",
    _hw_rule(7.4) == -2 and _hw_rule(8.6) == 2 and _hw_rule(8.0) == 0 and _hw_rule(0) == 0,
    (_hw_rule(7.4), _hw_rule(8.6), _hw_rule(8.0), _hw_rule(0)),
)

# 班级整体情况统计
from essay_grader import teacher as _teacher_module  # noqa: E402

_overview = _teacher_module._build_class_overview([
    {
        "student_name": "甲", "total_score": 20, "max_score": 25, "band": "第四档",
        "handwriting_average": 7.0, "handwriting": {"slant": 7, "spacing": 6, "size": 7, "roundness": 8, "corrections": 7},
        "handwriting_adjustment": -2,
        "errors": [{"type": "grammar", "type_label": "时态错误", "original": "He go"}],
        "spelling_errors": [{"wrong": "freind", "right": "friend"}] * 3,
        "plot_judgement": "【真实性】存疑；【贴合主题】贴合", "pacing_note": "第二段偏快",
    },
    {
        "student_name": "乙", "total_score": 22, "max_score": 25, "band": "第五档",
        "handwriting_average": 9.0, "handwriting": {"slant": 9, "spacing": 9, "size": 9, "roundness": 9, "corrections": 9},
        "handwriting_adjustment": 2,
        "errors": [{"type": "grammar", "type_label": "时态错误", "original": "She go"}],
        "spelling_errors": [],
        "plot_judgement": "【真实性】真实；【贴合主题】偏离", "pacing_note": "",
    },
])
check(
    "class overview",
    _overview["count"] == 2
    and _overview["average"] == 21.0
    and _overview["highest"] == 22 and _overview["lowest"] == 20
    and len(_overview["bands"]) == 2
    and _overview["handwriting"]["average"] == 8.0
    and _overview["top_errors"][0]["label"] == "时态错误"
    and _overview["plot"]["doubtful"] == ["甲"]
    and _overview["plot"]["off_theme"] == ["乙"]
    and any(item["name"] == "甲" for item in _overview["focus"]),
    _overview,
)

# ---------------------------------------------------------------- 教师学案
students = [{"student_name": "张三", "essay_text": "He go to the pool.", "student_key": (d.get("student_key") or "")}]
r = client.post("/api/teacher-handout", json={
    "students": students, "essay_type": "读后续写", "rubric": "gaokao",
    "provider": "deepseek", "model": "deepseek-v4-pro", "api_key": "sk-test",
    "thinking_enabled": False, "save_pdf": True,
})
d5 = r.get_json()
check("handout", r.status_code == 200 and d5.get("success") is True, d5.get("error"))
tmd = d5.get("teacher_markdown") or ""
check("handout structure", "本次作文类型" in tmd and "学生常犯错误" in tmd and "典型错句" in tmd, tmd[:160])
check("handout pdf", bool(d5.get("pdf_path")), d5.get("pdf_path"))

# Issue.txt 修改后，教师学案缓存必须失效（不能继续返回旧题目/旧要求）
from essay_grader import train_loader as _train_loader  # noqa: E402

_issue_orig_train2 = _train_loader.TRAIN_DIR
_issue_tmp2 = tempfile.mkdtemp(prefix="essay-handout-cache-")
_train_loader.TRAIN_DIR = _issue_tmp2
try:
    _hbody = {
        "students": [{"student_name": "张三", "essay_text": "He go to the pool.", "student_key": "handout-cache-k1"}],
        "essay_type": "小作文", "rubric": "gaokao",
        "provider": "deepseek", "model": "deepseek-v4-pro", "api_key": "sk-test",
        "thinking_enabled": False, "save_pdf": False,
    }
    _h1 = client.post("/api/teacher-handout", json=_hbody).get_json()
    _h2 = client.post("/api/teacher-handout", json=_hbody).get_json()
    check("handout cache hit", _h1.get("cached") is False and _h2.get("cached") is True,
          (_h1.get("cached"), _h2.get("cached")))
    client.post("/api/issue", json={"essay_type": "小作文", "content": "## 作文题目\n\n新的题目\n"})
    _h3 = client.post("/api/teacher-handout", json=_hbody).get_json()
    check("handout cache invalidated after issue edit",
          _h3.get("cached") is False and bool(_h3.get("teacher_markdown")), _h3.get("cached"))

    # 大班：超过 60 人自动压缩每人摘要，120 人以内都能一次生成；超过 120 才拒绝
    _many = [
        {"student_name": f"学生{i}", "essay_text": f"Essay number {i}.", "student_key": f"bulk-{i}"}
        for i in range(65)
    ]
    _h4 = client.post("/api/teacher-handout", json={**_hbody, "students": _many}).get_json()
    check("handout supports 65 students", _h4.get("success") is True and _h4.get("student_count") == 65,
          _h4.get("error"))
    _too_many = [
        {"student_name": f"学生{i}", "essay_text": f"Essay number {i}.", "student_key": f"bulk-{i}"}
        for i in range(121)
    ]
    r = client.post("/api/teacher-handout", json={**_hbody, "students": _too_many})
    check("handout rejects >120", r.status_code == 400 and "120" in (r.get_json().get("error") or ""),
          r.get_json())
finally:
    _train_loader.TRAIN_DIR = _issue_orig_train2
    shutil.rmtree(_issue_tmp2, ignore_errors=True)

# 大班压缩摘要：完整版带错误解释，压缩版只留前几条错误、不带解释
_compact_input = {
    "student_name": "甲", "total_score": 20, "max_score": 25, "band": "第四档",
    "handwriting_adjustment": -2, "teacher_note": "时态需巩固",
    "errors": [{"type_label": "时态错误", "original": "He go", "corrected": "He goes",
                "explanation": "第三人称单数需要加 s。"}],
}
_full_text = _teacher_module._summary_text_for(_compact_input, compact=False)
_compact_text = _teacher_module._summary_text_for(_compact_input, compact=True)
check(
    "compact summary shorter",
    "第三人称单数需要加 s。" in _full_text and "第三人称单数需要加 s。" not in _compact_text
    and "He go" in _compact_text and "书写加减分：-2" in _compact_text,
    _compact_text,
)

# ---------------------------------------------------------------- 报告下载与安全
r = client.get("/api/reports/" + str(pdf_path).replace("/", "%2F"))
check("report download", r.status_code == 200 and r.data[:4] == b"%PDF", (r.status_code, r.data[:4]))

r = client.get("/api/reports/..%2F..%2Fmain.py")
check("path traversal blocked", r.status_code in (400, 403, 404), r.status_code)

r = client.get("/api/reports/zip?files=" + quote(pdf_path, safe=""))
check("zip", r.status_code == 200 and r.data[:2] == b"PK", (r.status_code, r.data[:4]))
if r.data[:2] == b"PK":
    with zipfile.ZipFile(io.BytesIO(r.data)) as zf:
        check("zip content", len(zf.namelist()) >= 1, zf.namelist())

# ---------------------------------------------------------------- 参数校验
r = client.post("/api/grade", json=grade_payload(provider=""))
check("validate missing provider", r.status_code == 400, r.status_code)
r = client.post("/api/grade", json=grade_payload(api_key=""))
check("validate missing key", r.status_code == 400, r.status_code)
r = client.post("/api/grade", json=grade_payload(provider="local", base_url=""))
check("validate local base", r.status_code == 400, r.status_code)
r = client.get("/api/open-issue?essay_type=不存在")
check("open issue invalid", r.status_code == 400, r.status_code)

# ---------------------------------------------------------------- Markdown 渲染细节
rc = rubrics.get_rubric_config("gaokao", "读后续写")
rep_md = report.render_markdown(
    report.normalize_report(dict(FAKE_REPORT), rc, True, handwriting={"average": 7.8}),
    student_name="张三", essay_type="读后续写", rubric_config=rc, word_count=118,
    handwriting={"average": 7.8},
)
check("handwriting cell dedup", "书写平均 7.6 分，卷面" not in rep_md and rep_md.count("书写平均") <= 1, [l for l in rep_md.splitlines() if "书写" in l][:3])

# ---------------------------------------------------------------- 新增防护与修复的回归
from essay_grader import routes as routes_module  # noqa: E402
from essay_grader import teacher as teacher_module  # noqa: E402
import main as main_module  # noqa: E402

# ZIP 条目名规范化：拒绝 .. 与绝对路径，防止解压时写到目录之外
check("arcname normalize", routes_module._safe_arcname("1215 读后续写/../a.pdf") == "a.pdf",
      routes_module._safe_arcname("1215 读后续写/../a.pdf"))
for _bad in ("../x.pdf", "a/../../x.pdf", "/etc/passwd", "C:\\Windows\\win.ini"):
    try:
        routes_module._safe_arcname(_bad)
        check(f"arcname reject {_bad}", False, "未拒绝")
    except ValueError:
        check(f"arcname reject {_bad}", True)

_dir = os.path.dirname(str(pdf_path))
r = client.get("/api/reports/zip", query_string={"files": [f"{_dir}/../{pdf_path}", pdf_path]})
check("zip no traversal entry", r.status_code == 200 and r.data[:2] == b"PK", r.status_code)
if r.data[:2] == b"PK":
    with zipfile.ZipFile(io.BytesIO(r.data)) as zf:
        names = zf.namelist()
        check("zip entry safe", bool(names) and all(".." not in name and not name.startswith("/") for name in names), names)
        check("zip dedup", len(names) == len(set(names)), names)

# 「打开本地文件/目录」只允许本机页面触发
r = client.get("/api/open-output", headers={"Sec-Fetch-Site": "cross-site"})
check("open-output cross-site blocked", r.status_code == 403, r.status_code)
r = client.get("/api/open-output", headers={"Origin": "https://evil.example.com"})
check("open-output foreign origin blocked", r.status_code == 403, r.status_code)
r = client.get("/api/open-issue?essay_type=读后续写", headers={"Sec-Fetch-Site": "cross-site"})
check("open-issue cross-site blocked", r.status_code == 403, r.status_code)
r = client.get("/api/open-issue?essay_type=读后续写", headers={"Host": "evil.example.com"})
check("open-issue rebinding blocked", r.status_code == 403, r.status_code)

# ---------------------------------------------------------------- Issue.txt 在线读写
_issue_orig_train = _train_loader.TRAIN_DIR
_issue_tmp = tempfile.mkdtemp(prefix="essay-issue-")
_train_loader.TRAIN_DIR = _issue_tmp
try:
    r = client.get("/api/issue?essay_type=读后续写")
    _d = r.get_json()
    check("issue read missing", r.status_code == 200 and _d.get("ok") is True and _d.get("exists") is False, _d)

    _sample = "## 作文题目\n\n测试题目：AI 时代是否还要学外语。\n\n## 写作要求\n\n词数 80 左右。\n"
    r = client.post("/api/issue", json={"essay_type": "读后续写", "content": _sample})
    _d = r.get_json()
    check("issue save ok", r.status_code == 200 and _d.get("ok") is True and _d.get("chars") == len(_sample), _d)
    _saved = os.path.join(_issue_tmp, "Continuous_Writing", "Issue.txt")
    check(
        "issue saved on disk",
        os.path.isfile(_saved) and open(_saved, "rb").read() == _sample.encode("utf-8"),
        _saved,
    )
    r = client.get("/api/issue?essay_type=读后续写")
    _d = r.get_json()
    check("issue read back", r.status_code == 200 and _d.get("content") == _sample, _d.get("content"))
    _info = _train_loader.load_issue_info("读后续写")
    check(
        "issue parsed after save",
        _info.prompt_text == "测试题目：AI 时代是否还要学外语。" and "80" in _info.requirements,
        (_info.prompt_text, _info.requirements),
    )
    # CRLF 会被规范为 LF，保证写入文件与编辑框内容一致
    r = client.post("/api/issue", json={"essay_type": "小作文", "content": "## 作文题目\r\n\r\nA\r\n"})
    _d = r.get_json()
    _applied = os.path.join(_issue_tmp, "Applied_Writing", "Issue.txt")
    check(
        "issue save creates dir + normalizes newline",
        r.status_code == 200 and _d.get("ok") is True and os.path.isfile(_applied)
        and open(_applied, "rb").read() == b"## \xe4\xbd\x9c\xe6\x96\x87\xe9\xa2\x98\xe7\x9b\xae\n\nA\n",
        (r.status_code, _d),
    )

    # UTF-8 BOM / GBK 编码的 Issue.txt 也要能正确读出并解析（Windows 记事本可能存成这两种）
    with open(_applied, "wb") as _fh:
        _fh.write(b"\xef\xbb\xbf" + "## 作文题目\n\nBOM 题目\n\n## 写作要求\n\n词数 70 左右\n".encode("utf-8"))
    _d = client.get("/api/issue?essay_type=小作文").get_json()
    _bom_info = _train_loader.load_issue_info("小作文")
    check(
        "issue BOM handled",
        _d.get("content", "").startswith("## 作文题目")
        and _bom_info.prompt_text == "BOM 题目" and "70" in _bom_info.requirements,
        (_d.get("content", "")[:12], _bom_info.prompt_text, _bom_info.requirements),
    )
    with open(_applied, "wb") as _fh:
        _fh.write("## 作文题目\n\nGBK 题目\n".encode("gbk"))
    _d = client.get("/api/issue?essay_type=小作文").get_json()
    _gbk_info = _train_loader.load_issue_info("小作文")
    check(
        "issue GBK handled",
        "GBK 题目" in _d.get("content", "") and _gbk_info.prompt_text == "GBK 题目",
        (_d.get("content", "")[:20], _gbk_info.prompt_text),
    )

    # 「##标题」不带空格也能识别分段，但「### 小标题」不能被当成二级分段
    with open(_applied, "wb") as _fh:
        _fh.write(
            "##作文题目\n\n无空格标题题目\n\n##写作要求\n\n词数 90 左右\n\n### 补充说明\n\n小标题仍归入写作要求\n".encode("utf-8")
        )
    _info = _train_loader.load_issue_info("小作文")
    check(
        "issue heading without space",
        _info.prompt_text == "无空格标题题目" and "90" in _info.requirements and "补充说明" in _info.requirements,
        (_info.prompt_text, _info.requirements),
    )

    r = client.get("/api/issue?essay_type=不存在")
    check("issue read invalid type", r.status_code == 400, r.status_code)
    r = client.post("/api/issue", json={"essay_type": "不存在", "content": "x"})
    check("issue save invalid type", r.status_code == 400, r.status_code)
    r = client.post("/api/issue", json={"essay_type": "读后续写", "content": 123})
    check("issue save non-string", r.status_code == 400, r.status_code)
    r = client.post("/api/issue", json={"essay_type": "读后续写", "content": "x" * 200001})
    check("issue save too long", r.status_code == 400, r.status_code)
    r = client.post("/api/issue", json={"essay_type": "读后续写", "content": "x"},
                    headers={"Sec-Fetch-Site": "cross-site"})
    check("issue save cross-site blocked", r.status_code == 403, r.status_code)
    r = client.post("/api/issue", json={"essay_type": "读后续写", "content": "x"},
                    headers={"Origin": "https://evil.example.com"})
    check("issue save foreign origin blocked", r.status_code == 403, r.status_code)
    r = client.get("/api/issue?essay_type=读后续写", headers={"Host": "evil.example.com"})
    check("issue read rebinding blocked", r.status_code == 403, r.status_code)
finally:
    _train_loader.TRAIN_DIR = _issue_orig_train
    shutil.rmtree(_issue_tmp, ignore_errors=True)

# 超长文本直接拒绝，避免提示词被撑爆
r = client.post("/api/grade", json=grade_payload(essay="a " * 20000))
check("essay too long", r.status_code == 400 and "过长" in (r.get_json().get("error") or ""), r.get_json())

# 学案缓存键：没有 student_key 的学生不能撞成同一份学案
_id_a = teacher_module._student_identity({"student_name": "甲", "essay_text": "He go to the pool."})
_id_b = teacher_module._student_identity({"student_name": "乙", "essay_text": "He go to the pool."})
check("teacher identity distinct", _id_a and _id_b and _id_a != _id_b, (_id_a, _id_b))
_k1 = teacher_module._cache_key("读后续写", "gaokao", [_id_a], "deepseek", "m", True)
_k2 = teacher_module._cache_key("读后续写", "gaokao", [_id_b], "deepseek", "m", True)
_k3 = teacher_module._cache_key("读后续写", "gaokao", [_id_a], "deepseek", "m", False)
check("teacher cache key distinct", len({_k1, _k2, _k3}) == 3, (_k1, _k2, _k3))

# 启动入口：端口先绑定再服务，不存在「探测空闲、启动时已被占用」的竞态
_server = main_module._bind_server(app)
check("bind server port", 5000 <= _server.server_port <= 5099, _server.server_port)
_server.server_close()

# PDF 字体注册：并发下只注册一次（子进程里跑，避免污染当前进程已注册的字体）
_CONCURRENCY_SCRIPT = r"""
import sys, threading
sys.path.insert(0, sys.argv[1])
from reportlab.pdfbase import pdfmetrics
from essay_grader import pdf_gen

calls = []
original = pdfmetrics.registerFont

def counting(font):
    calls.append(getattr(font, "fontName", "?"))
    return original(font)

pdfmetrics.registerFont = counting
errors = []

def worker():
    try:
        pdf_gen._register_fonts()
        pdf_gen._serif_bold()
    except Exception as exc:  # noqa: BLE001
        errors.append(repr(exc))

threads = [threading.Thread(target=worker) for _ in range(8)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()

print("CALLS", len(calls), calls)
print("ERRORS", errors)
ok = (not errors) and pdf_gen._FONT_READY and len(calls) <= 3
sys.exit(0 if ok else 1)
"""
import subprocess  # noqa: E402

_proc = subprocess.run(
    [sys.executable, "-c", _CONCURRENCY_SCRIPT, ROOT],
    capture_output=True, text=True, encoding="utf-8", errors="replace",
)
check("pdf font register once", _proc.returncode == 0, (_proc.stdout or "") + (_proc.stderr or ""))

shutil.rmtree(_SMOKE_OUTPUT_DIR, ignore_errors=True)

print()
print(f"RESULT: {PASSED} passed, {FAILED} failed")
sys.exit(1 if FAILED else 0)
