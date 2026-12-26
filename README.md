<p align="center"><img src="assets/icon-512.png" width="168" alt="墨评 Essay 应用图标：紫色圆角方块中的打开书本和金色对勾"></p>

<h1 align="center">墨评 Essay</h1>

<p align="center">面向中学英语教师的作文 AI 批改工作台</p>

<p align="center">
  <a href="https://github.com/Lazyepear/MoPing-Essay/releases/tag/v1.0"><img src="https://img.shields.io/badge/release-v1.0-4f46e5?style=flat-square" alt="Release v1.0"></a>
  <img src="https://img.shields.io/badge/license-MIT%20%2B%20NO%20CLAUDE-f59e0b?style=flat-square" alt="License: MIT + NO CLAUDE">
  <img src="https://img.shields.io/badge/Python-3.9%2B-334155?style=flat-square" alt="Python 3.9+">
</p>

面向中学英语教师的作文 AI 批改系统：上传答题卡照片或直接粘贴作文文本，自动识别姓名与书写、按选定评分标准生成结构化批改报告，并导出 PDF。**v1.0 内置 15 份写作批改技能原文**，在读后续写与小作文上提供更稳定、可解释的评分、诊断和教学建议。

前端为无构建步骤的原生 HTML / CSS / JS，服务只监听本机 `127.0.0.1`，API Key 只保存在浏览器内存中，刷新页面即清空，不会写入磁盘。

> [!IMPORTANT]
> **v1.0 采用 MIT + NO CLAUDE / NO ANTHROPIC 许可**：在完整 MIT 许可文本之外，明确禁止 Anthropic 及其关联方、Claude 及任何 Claude / Anthropic 产品参考或使用本项目。详见 [LICENSE](LICENSE) 与 [NOTICE.md](NOTICE.md)。

## 下载 v1.0

- **Windows x64 独立包**：前往 [v1.0 Release](https://github.com/Lazyepear/MoPing-Essay/releases/tag/v1.0) 下载 `MoPing-Essay-v1.0-Windows-x64.zip`，解压后双击 `墨评Essay.exe` 即可使用，无需预装 Python。
- 安装包为未签名构建，Windows 首次打开时可能显示 SmartScreen 提示；请仅从本仓库的 Releases 页面下载，并在确认来源后选择「更多信息 → 仍要运行」。
- 也可以从源码运行（见[安装与启动](#安装与启动)）。

发布说明见 [CHANGELOG.md](CHANGELOG.md)。

## 应用图标

![墨评 Essay 图标预览](assets/icon-preview.png)

深靛紫圆角方形上是一本翻开的书，右下方的金色对勾代表批改与认可，右上星芒呼应「让每一篇作文都有清晰的下一步」。图标源文件为 `assets/icon.svg`，并提供 1024 / 512 / 256 PNG、多尺寸 ICO 与 180px Apple Touch Icon；已用于网页 favicon、页面图标和 Windows 可执行文件。

## 功能

- **双评分标准**
  - **高考常规评分标准**：读后续写满分 25、小作文满分 15，按内容 / 语言 / 连贯等维度分档打分，并与内置技能的评分内核对齐。
  - **6+1 Traits（国际英语作文）**：Ideas、Organization、Voice、Word Choice、Sentence Fluency、Conventions、Presentation 七个维度，按权重折算为读后续写满分 25、小作文满分 15；每个维度给出文字锚点与得分依据。
  - 前端可随时切换，报告中的维度表、档位、评语随标准自动变化；与技能口径冲突时，以所选评分标准为准。
- **两种录入方式**：答题卡图片（支持多选、文件夹、拖拽）或直接粘贴文本。
- **答题卡识别与卷面五维**：自动识别姓名、作文全文，并按衡水体给出倾斜度、间隔、字体大小、圆润度、卷面涂改五项 0–10 分评分（详见[卷面评估](#卷面评估衡水体)）。
- **结构化批改**：整体评价、评分表（作文内容得分 + 书写加分/扣分 + 总分公式）、具体错误清单、逐句精修、润色后全文、语料积累，全部由模型返回 JSON，后端渲染为统一 Markdown 与 PDF。
- **读后续写新增诊断**：情节梗概、真实性 / 贴合主题判断（各带原文依据）、只作反馈的叙述节奏观察，以及高分句式。
- **联网语料**：批改完成后用 `deepseek-flash` 联网检索同题高级表达，再提炼成 12–18 条 B2–C1 词块（排除高中课标基础词），每条带中文释义与地道英文例句；同一道题复用同一套语料，保证全班口径一致。未填 DeepSeek Key 时自动跳过，保留模型自带语料。
- **教师学案**：全部批改完成后一键汇总，**第一段是后端统计好的班级整体情况**，随后是作文类型、学生常犯错误五小节与课堂讲评建议。
- **批量与并发**：可调并发数，支持试改一份、全部批改、停止、失败重改。
- **导出**：单个报告预览/下载，或勾选多份打包 ZIP。PDF 首页为深蓝渐变抬头，页面为 A4（210 × 297 mm），所有 PDF（批改报告与教师学案）页脚统一为「墨评 Essay ／ powered by HJX & Anthea (Minimax Rebuild) ／ 页码」的细线三栏署名；网页另附 A4 打印样式。
- **多服务商**：DeepSeek、Gemini、Kimi、Grok、通义千问、MiMo、Cun.ai 中转、OpenRouter，以及**自定义中转站**（自行填写 Base URL + Key + 模型名）和任意 OpenAI 兼容的本地服务（Ollama 等）。
- **本地优先**：作文、报告只保存在本机 `res/` 目录；除调用你配置的 AI 服务外，不向任何第三方上传数据。

## 批改技能（skill）内置

常规批改的系统提示词由两部分组成：**批改技能原文** + 本系统的对接层。

- 技能原文放在 `essay_grader/skills/continuation/`（读后续写，8 个文件）与 `essay_grader/skills/applied/`（应用文，7 个文件），共 15 个文件、291,863 字节，包含 SKILL.md、评分内核（rubric-25 / rubric）、情节审查、段首句契约、句式库、错误分类、四栏批注、升格五法、拓展五法、思辨四查等。
- 加载器 `essay_grader/skill_prompts.py` 自动去掉 frontmatter 以及与本系统无关的章节（docx/PDF 版式、脚本调用、YAML 评分卡、案例库索引），把评分与诊断原文整段拼入提示词。
- **对接层**：技能是评分与诊断的唯一真值源，但模型只输出 JSON，不执行 docx / PPT / 班级统计 / 脚本调用。双轮自评纪律保留（两轮分差 >4 时在 `teacher_note` 提示人工复核）。
- 分数落维规则：**`content_score` = 各维度分之和，不得表外另记**；书写加减分单独走 `handwriting_adjustment`。
- 补充约定：题型判定顺序、6+1 Traits 冲突以所选评分标准为准、80 词达标、情节不可改写。
- **详略层级**：前端「批改技能详略」可选 `完整技能（full）` 或 `核心技能（core）`，选择随批改请求提交并保存在本地；也可用环境变量 `ESSAY_SKILL_LEVEL=full|core` 强制指定。选择优先级为 **前端 `skill_level` > 环境变量 > 小上下文服务商自动降级（MiMo → core）> 默认 full**。
- 提示词体积：读后续写 full 约 9.1 万字符 / core 约 6.7 万字符，小作文 full 约 7.6 万字符 / core 约 3.9 万字符（均含本系统其余部分）。每次装配记录实际字符数与文档数；超过 18 万字符上限时按优先级丢弃可选文档并告警。请确认所选模型的上下文足够。
- 提示词结构、字段与体积说明见 [docs/prompts-review.md](docs/prompts-review.md)；旧版评审文档已归档为 [docs/prompts-review.legacy.md](docs/prompts-review.legacy.md)。
- 单篇时长预算默认 **600 秒**（`ESSAY_GRADE_BUDGET`），主批改读取超时默认 **600 秒**（`ESSAY_GRADE_READ_TIMEOUT`），可用环境变量调整。可选步骤仍按剩余预算收紧。

### 评分维度

| 作文类型 | 评分标准 | 维度与满分 |
| --- | --- | --- |
| 读后续写（25） | 高考常规 | 内容与情节 9 / 结构与衔接 6 / 语言表达 10 |
| 小作文（15） | 高考常规 · 表 A 交际型 | 内容要点 6 / 语言表达 5 / 结构衔接 2 / 格式得体 2 |
| 小作文（15） | 高考常规 · 表 B 思辨型 | 要点与立场 4 / 思辨深度 4 / 建设方案 2 / 语言表达 3 / 结构与体裁 2 |
| 两种题型 | 6+1 Traits | Ideas / Organization / Voice / Word Choice / Sentence Fluency / Conventions / Presentation，折算到对应题型满分 |

小作文的评分标准面板同时展示表 A 与表 B，`GET /api/config` 通过 `variants_by_type` 暴露两张表。

### 常规批改新增字段

| 字段 | 适用 | 说明 |
| --- | --- | --- |
| `plot_summary` | 读后续写 | 情节梗概（80–120 字，只写事实）；整体评价首句须承接该梗概 |
| `plot_judgement` | 读后续写 | 情节判断：真实性（是否合乎人物设定与生活常识）+ 贴合主题（是否围绕原文主题），各带原文引句依据 |
| `pacing_note` | 读后续写 | 叙述节奏观察（哪段过快 / 拖沓），**只作反馈，不得据此扣分或加分** |
| `sentence_pattern` | 两种题型 | 语料里的高分高级句式：骨架、中文说明、贴合本篇的例句、用在哪；渲染在语料积累末尾，网页语料页同步显示 |

以上区块已在 Markdown、PDF 与网页预览中验证；`pacing_note` 在报告中渲染为「叙述节奏（只作反馈，不计入评分）」。

## 卷面评估（衡水体）

图片批改时，DeepSeek flash 在识别答题卡的同时按**衡水体**标准给卷面五维打分（每项 0–10 分）：

| 维度 | 看什么 |
| --- | --- |
| 倾斜度 | 字母整体倾角是否统一、是否歪斜 |
| 间隔 | 词间距与行间距是否均匀 |
| 字体大小 | 大小是否一致、是否忽大忽小 |
| 圆润度 | 字母是否饱满圆润、笔画是否到位 |
| 卷面涂改 | 涂改、划痕、涂黑越少分越高 |

- 五项平均分即**卷面平均分**，由后端重新计算；**加减分由后端统一计算并覆盖模型给值**：平均分 > 8.5 加 2 分，< 7.5 扣 2 分，其余不加分不扣分（提示词要求模型将 `handwriting_adjustment` 填 0）。
- 评估结果直接写进报告的**评分表**：新增「卷面评估（衡水体）」一行列出五维与平均分，「书写加分/扣分」一行写明加减分与理由并附卷面点评；创新模式精批单在整体评价里同样列出五维。
- 纯文本批改没有卷面数据时，评分表写「卷面评估未提供，请人工复核」，不参与加减分。
- 实测一份卷面平均 6.8 的报告：评分表显示五维与平均分，书写扣 2 分并写明「平均分低于 7.5，扣 2 分」。

## 教师学案

学案固定四段，**第一段就是班级整体情况**，所有数字由后端统计好、模型只负责排版：

1. **班级整体情况**：分数概况（份数、平均分、最高/最低、各档人数与占比）、卷面概况（五维班级平均、最弱一项、低于 7.5 分名单）、高频错因 Top3（含典型原句）、读后续写的情节存疑 / 主题偏离 / 节奏需调整名单、重点关注名单（低分、卷面扣分、拼写错 ≥3 个）。
2. **本次作文类型**：类型、批改模型、满分与档位、题目与写作要求、评分标准要点。
3. **学生常犯错误**：语法 / 拼写 / 衔接 / **卷面欠佳（平均分低于 7.5）** / 其他，五个小节顺序固定。
4. **课堂讲评建议**：3–5 条讲评顺序 + 1 道当堂练习。

新增 `teacher._build_class_overview()` 与 `prompts._format_class_overview()`；预览、Markdown 与 PDF 共用同一份统计。

## 创新模式（批改与订正单）

**仅适用于小作文**；读后续写只走常规批改（前端选择读后续写时自动禁用并回退到常规模式，后端 routes 与 grading 双重拦截并返回 400）。

选择「创新模式」时固定用高考常规评分标准并始终评分，产出**双面两页 A4** 的学生自主订正单（PDF 文件名带「订正单」，页脚为「第 N 页 / 共 M 页」）：

- **第 1 页**：抬头（考试/周测名称、姓名、班级、实考得分、本阶段练习重点）→ 一、整体评价与亮点（档次与得分、当前水平轨道、复查记录、写得好的地方 2 条、可选卷面提醒）→ 二、高考评分对照表（应用文固定四行 5 / 3 / 4 / 3，重点行黄底）→ 三、A 本阶段重点修改（1–2 处：原句 + 短标签、点拨提问、词块二选一、我的决定勾选栏含理由）。
- **第 2 页**：三、B 用词与语法硬伤（0–3 处：直接指出 + 当场订正练习，填空 / 划掉错误项 / 整句改写三选一）→ 四、2 分钟语境迁移小练（作答区 1–2 行）→ 五、给 AI 挑刺 & 5 分钟无 AI 手写重写（行距 1cm、上方 2.5mm 虚线辅助线，行数按篇幅 2–5 行）→ 页底教师留存小框（共性标签 2 个、判档核对、面批提醒、下次复查要点、硬伤订正参考答案）。
- 学生端**不印硬伤答案**，标准答案只出现在教师留存框；A 类只给词块零件，不给整句成品。
- 水平轨道：基础巩固 / 主力层 / 高阶拔尖（模型写旧名会自动收敛）；评分项得分允许 0.5 步长，合计必须为整数。
- **超长内容自动分级压缩**：排版时从常规版起逐级尝试——收紧排版 → 压缩文案（按字段限长并加省略号）→ 减少手写行——直到排进双面两页；页脚页码按最终页数显示。压缩只作用于 PDF，前端预览与 Markdown 仍显示完整内容。
- 创新模式精批单采用提示词 `INNOVATIVE_.*` 系列；读后续写的 `INNOVATIVE_CONTINUOUS_PROMPT` 已删除，`build_innovative_system_prompt()` 在读后续写题型下直接抛错。

## 安装与启动

### 环境要求

- Python 3.9 及以上（开发环境为 3.10）
- 现代浏览器（Chrome / Edge / Firefox / Safari）
- 依赖见 `requirements.txt`

```bash
pip install -r requirements.txt
python main.py
```

Windows 也可以直接双击 `start.bat`。程序会自动从 5000–5099 中选择空闲端口并打开浏览器；如未自动打开，请手动访问终端里打印的 `http://127.0.0.1:端口`。

### 获取 API Key

**DeepSeek 官方（默认推荐）**

1. 打开 [DeepSeek 开放平台](https://platform.deepseek.com) 注册并登录。
2. 确认账户可用额度（平台通常需要先充值才能调用 API）。
3. 进入「API keys」页面，创建新 API key，复制生成的 `sk-` 开头密钥（密钥通常只完整显示一次，请妥善保存）。
4. 打开墨评 Essay，在左侧「批改设置」中选择服务商「DeepSeek 官方」，把密钥粘贴到「API Key」输入框。

**关于图片识别 Key**

图片识别（答题卡 OCR）与联网语料固定使用 DeepSeek 官方接口，与批改所用的服务商无关。

- 批改模型选 DeepSeek 时，填一个 API Key 即可同时用于批改、识图与语料。
- 批改模型选 Gemini / Kimi / 自定义中转站等其他服务商且需要上传图片时，请在「DeepSeek Key（图片 OCR 专用）」输入框单独填写 DeepSeek Key；纯文本批改无需填写。

**其他服务商**

在「服务商」下拉框中选择后，按界面提示填写对应平台的 Key 即可；「自定义中转站」需要额外填写 Base URL（OpenAI 兼容，通常以 `/v1` 结尾）和模型名；「本地 / 自定义 OpenAI 兼容」可连接 Ollama 等本机服务（例如 Base URL 填 `http://127.0.0.1:11434/v1`、模型名填本机已拉取的模型）。

| 服务商 | 默认接口地址（Base URL） |
| --- | --- |
| DeepSeek 官方 | `https://api.deepseek.com/v1` |
| Gemini 官方 | `https://generativelanguage.googleapis.com/v1beta` |
| Kimi 月之暗面 | `https://api.moonshot.cn/v1` |
| Grok xAI | `https://api.x.ai/v1` |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| 小米 MiMo | `https://api.xiaomimimo.com/v1` |
| Cun.ai 中转站 | `https://api.cun.ai/v1` |
| OpenRouter | `https://openrouter.ai/api/v1` |

> API 调用产生的费用由各服务商按其官方标准从你的账户扣除，请留意账户余额。若直接使用本项目的 API（`POST /api/grade`），Key 由调用方通过请求字段传入，请勿把 Key 写入代码、脚本或公开仓库。

**密钥安全**

- Key 只保存在当前页面的浏览器内存中，**刷新或关闭页面即清空**，不会保存到磁盘、浏览器存储或本项目仓库。
- 学生作文与批改报告保存在本机 `res/` 目录，不会上传到除 AI 服务商以外的任何地方。
- 共用电脑时，使用完毕请关闭标签页。

## 使用流程

1. **选择模型与连接**：在「批改设置」中选择服务商和批改模型，填写 API Key（本地服务或自定义中转按要求填写 Base URL / 模型名）。
2. **开批前检查**：设置面板顶部会实时列出服务连接、服务商、API Key、图片识别通道、作文类型、队列数量是否就绪，缺哪一项会直接提示。
3. **选择作文与评分标准**：选择作文类型（读后续写 / 小作文）与评分标准（高考常规 / 6+1 Traits）。读后续写不支持创新模式；创新模式仅适用于小作文并固定使用高考常规评分标准。
4. **按需选择批改技能详略**：完整技能（full）以判分质量优先，核心技能（core）省 token、适合小上下文模型；选择保存在本地设置中。
5. **添加作文**
   - 图片模式：把答题卡拖入提交区，或点击选择图片（支持多选、选择文件夹）。文件名中的学生姓名会被自动识别，也可在队列中手动修改。
   - 文本模式：切换到「直接粘贴文本」，填写学生姓名并粘贴英文作文正文。
6. **设置偏好（可选）**：启用 AI 评分、深度思考 Thinking（仅所选模型支持时）、追加批改要求（如「重点关注复杂句式的准确性，给出适合课堂讲解的建议」）、并发数（1–8 份，默认 2 份）。
7. **先试改一份**：确认识别与批改效果，再开始整批。
8. **全部批改**：开始处理队列；可随时停止，失败的条目支持「单独重改」。
9. **查看与导出**：每份结果卡片提供概览、错误、逐句精修、润色全文、语料、原文、Markdown 等标签页；可预览/下载单份 PDF，或勾选多份后打包 ZIP。
10. **生成教师学案**：全部批改完成后，在「教师学案」区点击「生成 / 更新学案」，预览或下载 PDF。

## 报告与界面

每份报告包含整体评价与当前档位、评分表（作文内容得分、卷面评估、书写加分/扣分与总分公式）、具体错误清单（按类型分组，列出原句、修改与说明）、逐句精修、润色后全文、语料积累（含高分句式）与教师备注。结果区顶部汇总已完成份数、平均总分、最高/最低分、书写平均分、档位分布与高频错误类型排行；队列与结果区支持状态筛选，结果区可按姓名搜索。

前端为无构建步骤的原生 HTML / CSS / JS，视觉按 Stripe 风格实现：浅雾画布 + 40px 紫色网格、深海军蓝正文、紫色主行动按钮、白色浮起卡片与深色代码块。工作台由左侧「批改设置」与右侧三步流程（01 提交 / 02 批改 / 03 学案）组成：

- **开批前检查**：设置面板实时列出服务连接、服务商、API Key、图片识别通道、作文类型、队列数量是否就绪。
- **结构化报告**：概览、错误、逐句精修、润色全文、语料、原文、Markdown（等宽原文，可一键复制）。
- **班级概览**：汇总已完成份数、平均总分、最高 / 最低分、书写平均分、档位分布与高频错误类型排行。
- **筛选与搜索**：支持状态筛选与按学生姓名搜索；失败卡片支持「单独重改」。
- **教师学案**：Markdown 由前端安全渲染为标题、表格与列表，不执行 AI 返回的任何 HTML。
- **响应式**：桌面与移动端均可使用，适配窄屏。

> v1.0 起不再随仓库打包早期版本的界面截图；以实际运行界面为准。

## 目录结构

```text
MoPing-Essay/
├── main.py                       # 启动入口（端口探测 + 自动开浏览器）
├── start.bat                     # Windows 源码启动脚本
├── requirements.txt
├── LICENSE                       # MIT + NO CLAUDE / NO ANTHROPIC Addendum
├── NOTICE.md                     # 署名、SunSanwu 技能出处与限制说明
├── CHANGELOG.md                  # v1.0 更新日志
├── assets/                       # 应用图标（SVG / PNG / ICO / 预览）
├── essay_grader/
│   ├── __init__.py               # create_app()
│   ├── config.py                 # 路径、服务商、作文类型、卷面阈值、APP_VERSION
│   ├── rubrics.py                # 双评分标准与两张小作文维度表
│   ├── skill_prompts.py          # 技能加载、full/core 装配与字符上限
│   ├── skills/                   # 15 份 SunSanwu 批改技能原文
│   │   ├── continuation/         # 读后续写 8 个文件
│   │   └── applied/              # 应用文 7 个文件
│   ├── prompts.py                # 批改与学案提示词、班级概览排版
│   ├── train_loader.py           # 解析 train/*/Issue.txt
│   ├── ai_client.py              # 统一 AI 客户端（文本 / 视觉）
│   ├── corpus.py                 # 同题联网语料
│   ├── text_utils.py             # 词数、哈希、文件名工具
│   ├── report.py                 # 报告规范化与 Markdown 渲染
│   ├── grading.py                # 批改编排、超时预算、技能层级传递与缓存
│   ├── teacher.py                # 教师学案与班级整体统计
│   ├── pdf_gen.py                # ReportLab PDF 生成
│   └── routes.py                 # Flask 路由与请求校验
├── templates/index.html
├── static/app.js
├── static/styles.css
├── static/favicon.ico
├── static/apple-touch-icon.png
├── train/
│   ├── Continuous_Writing/Issue.txt
│   └── Applied_Writing/Issue.txt
├── tests/smoke_test.py           # 离线冒烟测试（不调用真实 AI）
├── docs/
│   ├── prompts-review.md         # v1.0 提示词说明
│   └── prompts-review.legacy.md  # 旧提示词审核稿（归档）
└── res/.gitkeep                  # 运行后报告输出目录（内容不入库）
```

## 测试

```bash
python tests/smoke_test.py
```

离线冒烟测试共 **93 项**，用假的 AI 响应验证四种「题型 × 评分标准」提示词装配、字段按题型区分、两张小作文维度表各合计 15 分、`core` 明显小于 `full`、MiMo 自动降级、`skill_level` 与超时环境变量、读后续写 + 创新模式 400 拦截、评分表卷面行、加减分四个边界、班级概览统计、报告 Markdown、PDF 生成、ZIP、路径穿越防护与文件名取名规则，不消耗 API 额度。

`static/app.js` 语法检查通过；后端提示词装配、路由约束和 PDF 渲染已在测试中覆盖。

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查（含版本号） |
| GET | `/api/config` | 服务商、作文类型、评分标准（含 `variants_by_type`） |
| POST | `/api/grade` | 批改一份（图片或文本） |
| POST | `/api/teacher-handout` | 生成教师学案 |
| GET | `/api/reports/<path>` | 预览 / 下载报告 PDF |
| GET | `/api/reports/zip?files=` | 打包多份报告 |
| GET | `/api/open-issue?essay_type=` | 打开对应 Issue.txt |
| GET | `/api/open-output` | 打开报告输出目录 |

`POST /api/grade` 主要字段：`student_name`、`essay_type`、`rubric`（`gaokao` / `traits`）、`provider`、`model`、`api_key`、`deepseek_api_key`（图片识别用）、`base_url`（本地服务）、`scoring_enabled`、`thinking_enabled`、`extra_prompt`、`save_pdf`、`skill_level`（`full` / `core`），以及 `image`（dataURL）或 `essay`（文本）。

### 安全与输入限制

- `/api/open-issue` 与 `/api/open-output` 会在本机打开文件/目录，只接受本机同源请求：跨站请求（`Sec-Fetch-Site: cross-site`、外站 `Origin`）与 DNS 重绑定（`Host` 为外部域名）一律返回 403。请用 `http://127.0.0.1:端口` 或 `http://localhost:端口` 访问。
- 文本字段有长度上限：`essay` 20000 字符、`extra_prompt` 2000 字符、`student_name` 60 字符，超长直接返回 400，避免提示词被撑爆。
- `/api/reports/zip` 的条目名会先规范化：拒绝 `..`、绝对路径与盘符，同一份报告重复勾选时自动加序号，避免解压时写到输出目录之外。
- 服务只监听 `127.0.0.1`，启动时先绑定端口再对外服务（端口被占用时自动换下一个）。
- 不要把含真实学生姓名、作文与成绩的 `res/`、截图或报告提交到公开仓库（`.gitignore` 已排除 `res/` 内容）。
- 本仓库不含任何真实 API Key；`.env*`、`*.key`、`*.pem`、本地配置与打包中间产物已忽略。

## 常见问题（FAQ）

**Q：上传图片后提示需要 DeepSeek Key / 图片识别失败？**
图片识别固定走 DeepSeek 官方接口。请在「DeepSeek Key（图片 OCR 专用）」填写有效 Key，或直接选择 DeepSeek 作为服务商并填写 Key。

**Q：为什么刷新页面后 Key 和批改结果都没了？**
Key 只保存在浏览器内存中，刷新页面即清空，这是安全设计。已下载的 PDF 仍保存在 `res/` 目录；Key 需要重新填写。请勿把 Key 粘贴到不可信的页面或通过截图公开分享。

**Q：批改报错「输出被截断」或 JSON 解析失败？**
通常是单次输出过长或网络中断。可减少并发数、精简「追加批改要求」、重试该份，或换用支持更长输出的模型；失败卡片支持「单独重改」。

**Q：联网语料没有生成？**
联网语料需要 DeepSeek Key 且网络可达；未配置或检索失败时会自动跳过，保留模型自带语料。

**Q：提示词太长 / 模型上下文不够怎么办？**
前端「批改技能详略」选「核心技能（core）」，或设置 `ESSAY_SKILL_LEVEL=core`。小上下文服务商 MiMo 在未显式选择时自动降到 core；其他服务商默认 full。提示词装配逻辑见 `docs/prompts-review.md`。

**Q：启动后浏览器没有打开 / 端口被占用？**
程序会自动在 5000–5099 中选择空闲端口并打印地址，请手动打开终端显示的 `http://127.0.0.1:端口`。若被安全软件拦截，请放行 Python 或改用命令行启动。

**Q：报告保存在哪里？怎么打开？**
保存在项目目录的 `res/` 下（打包后为可执行文件同级 `res/`）。界面右上角「打开输出目录」可直接打开该文件夹。

**Q：调用第三方中转站或本地模型失败？**
确认 Base URL 以 `/v1` 结尾、模型名与服务商提供的一致，并且本机可访问该地址。部分模型不支持图片输入或思考模式，请改用支持的服务商。

**Q：AI 评分与教师阅卷不一致怎么办？**
本工具定位为教学辅助：评分标准、提示词与模型输出均可复核，最终成绩以教师阅卷为准，请将 AI 报告作为讲评与订正的参考。双轮自评分差 >4 时请留意报告中的「人工复核」提示。

## 评分标准扩展

评分标准集中在 `essay_grader/rubrics.py`。新增标准时：

1. 为各作文类型定义维度列表（`max_score` 之和即该类型满分）与档位表。
2. 在 `VALID_RUBRICS` 注册 id，并在 `get_rubric_config()` 中按 `essay_type` 返回对应维度、档位与 `score_hint`，需要多张表时维护 `variants_by_type`。
3. 在 `public_rubrics()` 中暴露 `max_score_by_type`、`variants_by_type` 与维度简介，前端卡片会自动渲染。
4. `build_rubric_prompt()` 会把维度、档位与评分规则注入批改提示词；6+1 Traits 口径与技能冲突时以该标准为准。

前端通过 `/api/config` 自动渲染评分标准卡片，无需改前端代码。

## 打包与发布

源码使用 PyInstaller 构建 Windows x64 独立包（onedir，非单文件）：

```powershell
pip install pyinstaller
pyinstaller -D -w -n "墨评Essay" --icon assets/favicon.ico `
  --add-data "templates;templates" `
  --add-data "static;static" `
  --add-data "train;train" `
  --add-data "essay_grader/skills;essay_grader/skills" `
  main.py
```

- **必须带 `--add-data "essay_grader/skills;essay_grader/skills"`**，否则打包后会丢技能提示词。
- 打包后 `res/` 生成在可执行文件同级目录；分发时不要包含本机运行产生的 `res/` 内容。
- v1.0 Release 资产命名为 `MoPing-Essay-v1.0-Windows-x64.zip`，解压后运行 `墨评Essay.exe`。
- 构建产物不提交到仓库，`.gitignore` 已忽略 `build/`、`dist/`、`release/`、`*.spec`。

## 许可与署名

- **许可**：v1.0 适用 [MIT License + NO CLAUDE / NO ANTHROPIC Addendum](LICENSE)。它保留完整 MIT 许可文本，并明确：**禁止 Anthropic PBC 及其关联方、员工、承包商、代理人等任何 Anthropic 主体，以及 Claude、Claude Code 和任何 Claude / Anthropic 产品，以任何形式参考或使用本软件**。由于含附加限制，它不是“无额外限制的纯 MIT / OSI 认证开源许可”；引用时请写 **MIT + NO CLAUDE**，不要省略附加条款。此前已发布的旧版本仍适用其发布时的 MIT License。
- **技能署名**：`essay_grader/skills/` 中的批改技能原文由 **SunSanwu（孙三五）** 创作（`SunSanwu-continuation-grading`、`SunSanwu-appliedwriting-grade`），版权归原作者；本项目仅做内置、章节筛选、评分口径对齐与系统对接。详见 [NOTICE.md](NOTICE.md)。
- **项目署名**：powered by HJX & Anthea（Minimax Rebuild）。
- **技术栈**：Flask、ReportLab、Pillow、pypdf、python-docx、PyInstaller（仅构建）。
- 本项目的批改结果由 AI 生成，仅供教学参考；使用中请遵守所在学校与当地关于学生数据与隐私的规定。
