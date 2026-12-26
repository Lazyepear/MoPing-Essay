# 提示词结构说明（当前版本）

> 旧版评审文档已归档到 `docs/prompts-review.legacy.md`（描述的是接入批改技能之前的提示词，已不适用）。

## 1. 提示词由哪几块组成

常规批改的系统提示词在 `essay_grader/prompts.py::build_grade_system_prompt()` 里按顺序拼接：

| 顺序 | 块 | 来源 |
| --- | --- | --- |
| 1 | 角色 | `prompts._role()` |
| 2 | **批改技能原文** | `essay_grader/skill_prompts.py::skill_text()`，读取 `essay_grader/skills/<continuation|applied>/*.md` |
| 3 | 技能对接层 | `prompts._SKILL_ADAPTATION`：技能是真值源，但只输出 JSON；docx/PPT/班级统计/脚本不执行；双轮自评纪律保留 |
| 4 | 题型补充要求 | `prompts._CONTINUOUS_EXTRA` / `_APPLIED_EXTRA`：情节梗概、真实性与贴合主题判断、叙述节奏（不计分）、高分句式、题型判定与字数口径 |
| 5 | 语料检索要求 | `prompts._corpus_section()` |
| 6 | 输入变量与缺失处理 | 提示词内联 |
| 7 | 评分标准与档位 | `rubrics.build_rubric_prompt()` |
| 8 | 维度分使用方式、工作流程、书写规则、字符兼容 | `prompts._FLOW_*` / `_HANDWRITING_RULES` / `_OUTPUT_COMPAT` |
| 9 | 输出契约（JSON） | `JSON_SCHEMA_HINT` + `_schema_with_extras()` 注入的新增字段 |
| 10 | 润色原则、输出前自检 | `prompts._POLISH_*` / `_JSON_SELFCHECK` |
| 11 | 额外批改要求 | `train/` 目录内容（如有） |

创新模式（**仅小作文**）使用独立的 AfL 提示词 `prompts.INNOVATIVE_APPLIED_PROMPT`，不注入技能原文，避免与「不代写」的订正单规则冲突。

## 2. 技能文档与详略层级

- `essay_grader/skills/continuation/`：SKILL.md、rubric-25.md、plot-review.md、opening-check.md、theme-pipeline.md、character-portrayal.md、error-taxonomy.md、sentence-patterns.md
- `essay_grader/skills/applied/`：SKILL.md、rubric.md、taxonomy.md、annotation.md、expansion.md、critical.md、upgrade.md
- 加载时去掉 YAML frontmatter，以及与本系统无关的章节（版式、流水线、脚本、YAML 评分卡、案例库索引）。
- 详略层级 `skill_prompts.resolve_level()`：
  - 环境变量 `ESSAY_SKILL_LEVEL=full|core` 强制指定；
  - 小上下文服务商（`mimo`）自动降到 `core`（只保留评分与诊断内核）；
  - 默认 `full`。
- 体积参考：读后续写 full 约 8.1 万字符、core 约 5.7 万字符；小作文 full 约 6.7 万字符、core 约 3.0 万字符。

## 3. 新增输出字段

| 字段 | 适用 | 渲染位置 |
| --- | --- | --- |
| `plot_summary` | 读后续写 | 整体评价 · 情节梗概 |
| `plot_judgement` | 读后续写 | 整体评价 · 情节判断（真实性 + 贴合主题） |
| `pacing_note` | 读后续写 | 整体评价 · 叙述节奏（只作反馈，不计入评分） |
| `sentence_pattern` | 两种题型 | 语料积累 · 高分句式 |

后端在 `report.normalize_report()` 里收敛这些字段，`report.render_markdown()` 负责渲染，PDF 与网页预览都基于同一份 Markdown / 同一份 report 数据。

## 4. 时长预算

`grading.py` 里：

- `GRADE_TIME_BUDGET`（默认 600 秒，环境变量 `ESSAY_GRADE_BUDGET`）：单篇总预算，预算吃紧时跳过的只是篇幅压缩与联网语料。
- `GRADE_MAIN_TIMEOUT`（默认 `(20, 600)`，环境变量 `ESSAY_GRADE_READ_TIMEOUT`）：主批改调用的连接/读取超时。
- 可选步骤用 `budget_timeout()` 按剩余预算收紧，不影响核心步骤。

## 5. 卷面评估与加减分

- 识别阶段：`ai_client.build_vision_prompt()` 要求 DeepSeek flash 按衡水体给五维打分（倾斜度 / 间隔 / 字体大小 / 圆润度 / 卷面涂改），`vision_extract()` 把五维收敛为 0–10 整数并重算平均分。
- 评分阶段：`config.handwriting_adjustment_for(average)` 统一计算加减分（> 8.5 加 2，< 7.5 扣 2，其余 0；无手写信息不参与），`report.normalize_report()` 用它覆盖模型给的值。
- 提示词侧 `_HANDWRITING_RULES` 明确要求 `handwriting_adjustment` 一律填 0，卷面点评写进 `handwriting_note`。
- 渲染：常规报告评分表新增「卷面评估（衡水体）」一行；创新模式在整体评价里列出五维。

## 6. 教师学案结构

`prompts.TEACHER_SYSTEM_PROMPT` 固定四段：班级整体情况 → 本次作文类型 → 学生常犯错误（五小节）→ 课堂讲评建议。
班级整体情况的全部数字由 `teacher._build_class_overview()` 算好后经 `prompts._format_class_overview()` 拼进用户提示词，模型只排版、不计算。

## 7. 评分维度与技能对齐

- 读后续写（25 分）：内容与情节 9 / 结构与衔接 6 / 语言表达 10，对应技能 rubric-25 的 A / B / C；D 调节与硬伤扣分落到维度分里。
- 小作文（15 分）：交际型表 A（6 / 5 / 2 / 2）与思辨型表 B（4 / 4 / 2 / 3 / 2），由提示词按题型选用；`GET /api/config` 的 `variants_by_type` 同时暴露两张表，前端评分标准面板会都列出来。
- 6+1 Traits：技能里的分数口径作废，只沿用诊断流程与改写方法。
