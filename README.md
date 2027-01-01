<p align="center"><img src="assets/icon-512.png" width="168" alt="墨评 Essay 应用图标：紫色圆角方块中的打开书本和金色对勾"></p>

<h1 align="center">墨评 Essay</h1>

<p align="center">面向中学英语教师的作文 AI 批改工作台</p>

<p align="center">
  <a href="https://github.com/Lazyepear/MoPing-Essay/releases/latest"><img src="https://img.shields.io/badge/release-v1.1-4f46e5?style=flat-square" alt="Release v1.1"></a>
  <img src="https://img.shields.io/badge/license-MIT%20%2B%20NO%20CLAUDE-f59e0b?style=flat-square" alt="License: MIT + NO CLAUDE">
  <img src="https://img.shields.io/badge/Python-3.9%2B-334155?style=flat-square" alt="Python 3.9+">
</p>

面向中学英语教师的作文 AI 批改系统：上传答题卡照片或直接粘贴作文文本，自动识别姓名与书写、按选定评分标准生成结构化批改报告，并导出 PDF。内置 15 份写作批改技能原文，支持高考常规与 6+1 Traits 双评分标准。

前端为无构建步骤的原生 HTML / CSS / JS，服务只监听本机 `127.0.0.1`，API Key 只保存在浏览器内存中，刷新页面即清空，不会写入磁盘。

> [!IMPORTANT]
> **本项目采用 MIT + NO CLAUDE / NO ANTHROPIC 许可**：在完整 MIT 许可文本之外，明确禁止 Anthropic 及其关联方、Claude 及任何 Claude / Anthropic 产品参考或使用本项目。详见 [LICENSE](LICENSE) 与 [NOTICE.md](NOTICE.md)。

---

## 快速上手（约 5 分钟）

跟着下面 6 步走，从下载到拿到第一份批改报告。

### 第 1 步 · 下载并启动

- **Windows x64 独立包（推荐）**：前往 [Releases 最新版](https://github.com/Lazyepear/MoPing-Essay/releases/latest) 下载 `MoPing-Essay-v1.1-Windows-x64.zip`，解压后双击 **`墨评Essay.exe`** 即可使用，**无需安装 Python**。浏览器会自动打开批改工作台。
- 安装包为未签名构建，Windows 首次打开时可能显示 SmartScreen 提示：请仅从本仓库 Releases 页面下载，确认来源后选择「更多信息 → 仍要运行」。
- **从源码运行**：见[安装与启动（源码）](#安装与启动源码)。

启动后你会看到这样的工作台：左侧是「批改设置」，右侧是 01 提交 / 02 批改 / 03 学案 三步流程。

<p align="center"><img src="docs/screenshots/01-workbench.png" width="860" alt="墨评 Essay 批改工作台首屏：左侧批改设置，右侧提交与批改流程"></p>

### 第 2 步 · 申请 API Key 并填入（只做一次）

批改能力来自大模型 API，需要一个 API Key。**推荐 DeepSeek 官方**（价格低、支持图片识别、国内直连）：

1. 打开 [DeepSeek 开放平台](https://platform.deepseek.com)，用手机号注册并登录。
2. 在左侧菜单进入 **「API keys」** 页面，点击 **「创建 API key」**，随便起个名字（如 `墨评Essay`）。
3. 系统会生成一个 **`sk-` 开头的密钥**——**它只完整显示这一次**，请立即复制并保存好。
4. 新账户需要先充值才能调用 API：在「充值」页面按需充值（一个班 4 份作文的批量批改消耗通常不到 1 元，以平台实际计价为准）。
5. 回到墨评 Essay：左侧「批改设置」→ 服务商选 **「DeepSeek 官方」** → 把密钥粘贴到 **「API Key」** 输入框（图中蓝色高亮位置）。Key 只保存在浏览器内存里，**刷新页面后需重新粘贴**。

<p align="center"><img src="docs/screenshots/02-api-key.png" width="860" alt="在批改设置中选择 DeepSeek 官方并填写 API Key"></p>

**其他服务商**：在「服务商」下拉框选择后按提示填 Key 即可；「自定义中转站」需额外填写 Base URL（OpenAI 兼容，通常以 `/v1` 结尾）和模型名；「本地 / OpenAI 兼容」可连 Ollama 等本机服务。

| 服务商 | 默认接口地址（Base URL） |
| --- | --- |
| DeepSeek 官方（推荐） | `https://api.deepseek.com/v1` |
| Gemini 官方 | `https://generativelanguage.googleapis.com/v1beta` |
| Kimi 月之暗面 | `https://api.moonshot.cn/v1` |
| Grok xAI | `https://api.x.ai/v1` |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| 小米 MiMo | `https://api.xiaomimimo.com/v1` |
| Cun.ai 中转站 | `https://api.cun.ai/v1` |
| OpenRouter | `https://openrouter.ai/api/v1` |

> **图片识别 Key**：答题卡 OCR 与联网语料固定走 DeepSeek 接口。批改模型选 DeepSeek 时填一个 Key 即可；选其他服务商且要上传图片时，请在「DeepSeek Key（图片 OCR 专用）」单独填写。API 调用费用由各服务商按官方标准扣除，请留意余额。**不要把 Key 写进代码或公开仓库。**

### 第 3 步 · 选择作文类型与评分标准

- **作文类型**：读后续写（满分 25）或小作文（满分 15）。
- **评分标准**：高考常规（内容 / 语言 / 结构分档）或国际 6+1 Traits（七维度加权，折算到同一满分口径）。
- **批改技能详略**：完整技能（full）判分最准；核心技能（core）省 token，适合小上下文模型。

### 第 4 步 · 添加作文

两种方式任选：

- **答题卡图片**：把照片拖入提交区，或点「选择图片 / 选择文件夹」（支持多选）。自动识别学生姓名、作文全文与衡水体卷面五维。
- **直接粘贴文本**：切换到「直接粘贴文本」标签，填写学生姓名、粘贴英文作文，点「＋ 加入批改队列」。

<p align="center"><img src="docs/screenshots/04-submit-text.png" width="860" alt="在提交区粘贴作文文本并加入批改队列"></p>

### 第 5 步 · 开始批改并查看报告

- 建议先点 **「试改一份」** 验证效果，再点 **「全部批改」** 处理整个队列（并发数 1–8 可调，可随时停止）。
- 每份结果卡片带 7 个标签页：概览、错误、逐句精修、润色全文、语料、原文、Markdown。
- 结果区顶部有 **班级概览**：平均总分、最高 / 最低、档位分布与高频错误排行。

<p align="center"><img src="docs/screenshots/05-class-overview.png" width="860" alt="班级概览：平均总分、档位分布与高频错误类型"></p>

错误清单按类型分组，每条给出原句、改正与原因：

<p align="center"><img src="docs/screenshots/06-error-list.png" width="860" alt="错误清单标签页：按语法、词汇、拼写分组列出原句与改正"></p>

每份报告可 **预览 / 下载 PDF**（A4 排版，含评分表、逐句精修与语料），也可勾选多份打包 ZIP：

<p align="center"><img src="docs/screenshots/08-pdf-report.png" width="860" alt="PDF 批改报告预览弹窗"></p>

### 第 6 步 · 生成教师学案

全部批改完成后，在「03 学案」区点 **「生成 / 更新学案」**：先给后端统计好的班级整体情况，再按作文类型、学生常犯错误（语法 / 拼写 / 衔接 / 卷面 / 其他）与课堂讲评建议输出，可预览或下载 PDF，直接用于课堂讲评。

<p align="center"><img src="docs/screenshots/07-teacher-handout.png" width="860" alt="教师学案：班级整体情况、常犯错误与课堂讲评建议"></p>

### 附 · 编辑题目 Issue.txt（v1.1 新增）

题目描述不再需要去改文件：点顶栏 **「编辑 Issue.txt」** 打开弹窗，直接输入 / 粘贴题目与写作要求，点「保存到项目 Issue.txt」，**下一次批改立即生效**。也支持选择本地 issue.txt 文件载入后写回原文件。

<p align="center"><img src="docs/screenshots/03-issue-editor.png" width="860" alt="Issue.txt 编辑弹窗：直接输入保存或写回本地文件"></p>

### 附 · 更新提醒（v1.1 新增）

程序启动时会自动检查 GitHub 最新 Release（只提示、不自动改文件，可用环境变量 `ESSAY_NO_UPDATE_CHECK=1` 关闭）。发现新版本时，页面底部会出现「发现新版本 v1.x，点击下载」横幅，点开即达下载页。

---

## v1.1 更新摘要

- **题目 Issue.txt 输入优化**：新增顶栏「编辑 Issue.txt」弹窗，支持「保存到项目」与「写回本地文件」两种方式；UTF-8 / GB18030 编码兼容；保存后下一次批改立即生效。
- **大批量批改稳定性**：教师学案人数上限 60 → **120 份**，超过 60 份自动压缩学生摘要，避免提示词撑爆；学案缓存键纳入题目摘要与学生姓名；批改输出被截断后的 JSON 修复轮自动关闭思考模式，防止输出预算二次耗尽。
- **学案与界面细节美化**：学案 Markdown 表格渲染修复（支持单元格内转义竖线）、PDF / 页面署名统一、打印与移动端样式细节优化。
- **自动更新检查**：启动时后台对比 GitHub 最新 Release，页脚提示新版本下载入口，不打扰、不自动覆盖文件。

完整变更见 [CHANGELOG.md](CHANGELOG.md)。**与 v1.1 配套的批改技能（SKILLS）独立包也将随后推出。**

## 功能

- **双评分标准**
  - **高考常规**：读后续写满分 25（内容与情节 9 / 结构与衔接 6 / 语言表达 10），小作文满分 15（表 A 交际型 / 表 B 思辨型两张维度表）。
  - **6+1 Traits（国际）**：Ideas、Organization、Voice、Word Choice、Sentence Fluency、Conventions、Presentation 七维度加权，折算到同一满分口径；与技能口径冲突时以所选标准为准。
  - 前端可随时切换，报告中的维度表、档位、评语随标准自动变化。
- **两种录入方式**：答题卡图片（多选、文件夹、拖拽）或直接粘贴文本。
- **答题卡识别与卷面五维**：自动识别姓名、作文全文，并按衡水体给出倾斜度、间隔、字体大小、圆润度、卷面涂改五项 0–10 分评分；加减分由后端统一计算（平均分 > 8.5 加 2 分，< 7.5 扣 2 分）。
- **结构化批改**：整体评价、评分表（作文内容得分 + 书写加减分 + 总分公式）、具体错误清单、逐句精修、润色后全文、语料积累，全部由模型返回 JSON，后端渲染为统一 Markdown 与 PDF。
- **读后续写专项诊断**：情节梗概、真实性 / 贴合主题判断（各带原文依据）、只作反馈的叙述节奏观察、高分句式。
- **联网语料**：批改完成后用 DeepSeek 联网检索同题高级表达，提炼成 12–18 条 B2–C1 词块（排除课标基础词），同一道题全班复用同一套语料；未填 DeepSeek Key 时自动跳过。
- **教师学案**：全部批改完成后一键汇总，班级整体情况前置，支持最多 120 份的大班（超过 60 份自动压缩摘要）。
- **批量与并发**：可调并发数（1–8），支持试改一份、全部批改、停止、失败重改。
- **导出**：单份预览 / 下载 PDF，多份打包 ZIP；PDF 为 A4 排版，页脚统一「墨评 Essay ／ powered by Lazyepear (Minimax Rebuild) ／ 页码」。
- **多服务商**：DeepSeek、Gemini、Kimi、Grok、通义千问、MiMo、Cun.ai、OpenRouter、自定义中转站与任意 OpenAI 兼容本地服务（Ollama 等）。
- **本地优先**：作文与报告只保存在本机 `res/` 目录；除调用你配置的 AI 服务外，不向任何第三方上传数据。

## 批改技能（skill）内置

常规批改的系统提示词由两部分组成：**批改技能原文** + 本系统的对接层。

- 技能原文放在 `essay_grader/skills/continuation/`（读后续写，8 个文件）与 `essay_grader/skills/applied/`（应用文，7 个文件），共 15 个文件，包含 SKILL.md、评分内核（rubric-25 / rubric）、情节审查、段首句契约、句式库、错误分类、四栏批注、升格五法、拓展五法、思辨四查等。
- 加载器 `essay_grader/skill_prompts.py` 自动去掉 frontmatter 以及与本系统无关的章节（docx/PDF 版式、脚本调用、YAML 评分卡、案例库索引），把评分与诊断原文整段拼入提示词。
- **对接层**：技能是评分与诊断的唯一真值源，但模型只输出 JSON，不执行 docx / PPT / 班级统计 / 脚本调用。双轮自评纪律保留（两轮分差 >4 时在 `teacher_note` 提示人工复核）。
- 分数落维规则：**`content_score` = 各维度分之和，不得表外另记**；书写加减分单独走 `handwriting_adjustment`。
- **详略层级**：前端「批改技能详略」可选 `full`（完整技能）或 `core`（评分与诊断内核），优先级为 **前端选择 > 环境变量 `ESSAY_SKILL_LEVEL` > 小上下文服务商自动降级（MiMo → core）> 默认 full**。
- 提示词体积：读后续写 full 约 9.1 万字符 / core 约 6.7 万字符；小作文 full 约 7.6 万字符 / core 约 3.9 万字符。请确认所选模型上下文足够。
- 提示词结构与体积说明见 [docs/prompts-review.md](docs/prompts-review.md)。
- 单篇时长预算默认 **600 秒**（`ESSAY_GRADE_BUDGET`），主批改读取超时默认 **600 秒**（`ESSAY_GRADE_READ_TIMEOUT`），可用环境变量调整。

## 教师学案

学案固定四段，**第一段就是班级整体情况**，所有数字由后端统计好、模型只负责排版：

1. **班级整体情况**：份数、平均分、最高 / 最低、各档人数与占比；卷面五维班级平均与最弱一项；高频错因 Top 3（含典型原句）；重点关注名单。
2. **本次作文类型**：类型、批改模型、满分与档位、题目与写作要求、评分标准要点。
3. **学生常犯错误**：语法 / 拼写 / 衔接 / 卷面欠佳 / 其他，五个小节顺序固定。
4. **课堂讲评建议**：3–5 条讲评顺序 + 1 道当堂练习。

- **大班支持（v1.1）**：一次最多 **120 份**；超过 60 份时每名学生的摘要自动压缩为「分数 + 书写加减分 + 前 4 条错误 + 一句备注」，避免提示词过长导致生成失败。
- **缓存（v1.1）**：学案缓存键包含作文类型、评分标准、服务商、模型、思考开关、**Issue.txt 内容摘要**与**学生姓名**——改了题目或姓名后重新生成，不会返回旧学案。

## 创新模式（批改与订正单）

**仅适用于小作文**；读后续写只走常规批改（前端自动禁用，后端双重拦截并返回 400）。选择创新模式时固定用高考常规评分标准，产出**双面两页 A4** 学生自主订正单：整体评价与亮点、高考评分对照表、重点修改（词块二选一）、用词与语法硬伤订正练习、语境迁移小练、5 分钟无 AI 手写重写，页底附教师留存框（参考答案只在教师侧）。超长内容自动分级压缩排进两页。

## 安装与启动（源码）

### 环境要求

- Python 3.9 及以上（开发环境为 3.10）
- 现代浏览器（Chrome / Edge / Firefox / Safari）

```bash
pip install -r requirements.txt
python main.py
```

Windows 也可以直接双击 `start.bat`（优先使用项目自带的 `.venv`）。程序会自动从 5000–5099 中选择空闲端口并打开浏览器；设置环境变量 `ESSAY_NO_BROWSER=1` 可只启动服务不开浏览器（适合自动化场景）。

### 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `ESSAY_GRADE_BUDGET` | 600 | 单篇批改总预算（秒） |
| `ESSAY_GRADE_READ_TIMEOUT` | 600 | 主批改读取超时（秒） |
| `ESSAY_SKILL_LEVEL` | full | 强制技能详略层级（`full` / `core`） |
| `ESSAY_NO_BROWSER` | 未设置 | 设为 `1` 时启动不自动打开浏览器 |
| `ESSAY_NO_UPDATE_CHECK` | 未设置 | 设为 `1` 时关闭自动更新检查 |

## 目录结构

```text
MoPing-Essay/
├── main.py                       # 启动入口（端口探测 + 自动开浏览器 + 更新检查）
├── start.bat                     # Windows 源码启动脚本
├── requirements.txt
├── LICENSE                       # MIT + NO CLAUDE / NO ANTHROPIC Addendum
├── NOTICE.md                     # 署名、SunSanwu 技能出处与限制说明
├── CHANGELOG.md                  # 更新日志（v1.0 / v1.1）
├── assets/                       # 应用图标（SVG / PNG / ICO / 预览）
├── essay_grader/
│   ├── __init__.py               # create_app()
│   ├── config.py                 # 路径、服务商、作文类型、卷面阈值、APP_VERSION
│   ├── updater.py                # 自动更新检查（GitHub Releases，v1.1 新增）
│   ├── rubrics.py                # 双评分标准与两张小作文维度表
│   ├── skill_prompts.py          # 技能加载、full/core 装配与字符上限
│   ├── skills/                   # 15 份 SunSanwu 批改技能原文
│   ├── prompts.py                # 批改与学案提示词、班级概览排版
│   ├── train_loader.py           # 解析与保存 train/*/Issue.txt
│   ├── ai_client.py              # 统一 AI 客户端（文本 / 视觉）
│   ├── corpus.py                 # 同题联网语料
│   ├── text_utils.py             # 词数、哈希、文件名工具
│   ├── report.py                 # 报告规范化与 Markdown 渲染
│   ├── grading.py                # 批改编排、超时预算、JSON 修复轮与缓存
│   ├── teacher.py                # 教师学案与班级整体统计（大班压缩）
│   ├── pdf_gen.py                # ReportLab PDF 生成
│   └── routes.py                 # Flask 路由与请求校验
├── templates/index.html
├── static/app.js
├── static/styles.css
├── train/
│   ├── Continuous_Writing/Issue.txt
│   └── Applied_Writing/Issue.txt
├── tests/smoke_test.py           # 离线冒烟测试（116 项，不调用真实 AI）
├── docs/screenshots/             # 界面截图（README 教程用图）
├── docs/prompts-review.md        # 提示词说明
└── res/.gitkeep                  # 运行后报告输出目录（内容不入库）
```

## 测试

```bash
python tests/smoke_test.py
```

离线冒烟测试共 **116 项**（不消耗 API 额度）：提示词装配、维度表合计、技能详略降级、创新模式拦截、卷面加减分边界、班级概览统计、Issue.txt 读写与安全限制、自动更新版本比较与 `/api/update`、报告 Markdown、PDF 生成、ZIP、路径穿越防护等。

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查（含版本号） |
| GET | `/api/config` | 服务商、作文类型、评分标准（含 `variants_by_type`） |
| GET | `/api/update` | 自动更新检查结果（v1.1 新增） |
| POST | `/api/grade` | 批改一份（图片或文本） |
| POST | `/api/teacher-handout` | 生成教师学案 |
| GET | `/api/reports/<path>` | 预览 / 下载报告 PDF |
| GET | `/api/reports/zip?files=` | 打包多份报告 |
| GET | `/api/issue?essay_type=` | 读取对应 Issue.txt 原文（v1.1 新增） |
| POST | `/api/issue` | 保存 Issue.txt 内容（原子写入，v1.1 新增） |
| GET | `/api/open-issue?essay_type=` | 用系统默认程序打开 Issue.txt |
| GET | `/api/open-output` | 打开报告输出目录 |

### 安全与输入限制

- `/api/open-issue`、`/api/open-output`、`/api/issue` 只接受本机同源请求：跨站请求（`Sec-Fetch-Site: cross-site`、外站 `Origin`）与 DNS 重绑定一律返回 403。请用 `http://127.0.0.1:端口` 访问。
- 文本字段有长度上限：`essay` 20000 字符、`extra_prompt` 2000 字符、`student_name` 60 字符、Issue.txt 200000 字符，超长返回 400。
- `/api/reports/zip` 条目名先规范化：拒绝 `..`、绝对路径与盘符，重复勾选自动加序号。
- 服务只监听 `127.0.0.1`；启动时先绑定端口再对外服务（端口占用自动换下一个）。
- **不要把含真实学生姓名、作文与成绩的报告或截图提交到公开仓库**（`.gitignore` 已排除 `res/` 内容）。
- 本仓库不含任何真实 API Key；`.env*`、`*.key`、`*.pem` 与打包中间产物已忽略。

## 常见问题（FAQ）

**Q：上传图片后提示需要 DeepSeek Key / 图片识别失败？**
图片识别固定走 DeepSeek 官方接口。请在「DeepSeek Key（图片 OCR 专用）」填写有效 Key，或直接选择 DeepSeek 作为服务商。

**Q：为什么刷新页面后 Key 和批改结果都没了？**
Key 只保存在浏览器内存中，刷新即清空，这是安全设计。已下载的 PDF 仍保存在 `res/`；Key 需重新粘贴。请勿把 Key 截图公开。

**Q：批改报错「输出被截断」或 JSON 解析失败？**
v1.1 起失败后自动进入「无思考修复轮」重排 JSON，成功率明显提升；仍失败可减少并发数、精简「追加批改要求」，或对失败卡片点「单独重改」。

**Q：一个班 100 多人，学案能一次生成吗？**
可以。v1.1 起学案上限提升到 120 份，超过 60 份自动压缩学生摘要；队列超出上限时前端会提示先减少队列。

**Q：改了作文题目后，生成的学案还是旧题目？**
v1.1 已修复：题目（Issue.txt）内容参与学案缓存键，改题后重新生成即为新学案。

**Q：启动后浏览器没有打开 / 端口被占用？**
程序会自动在 5000–5099 中选择空闲端口并打印地址，手动打开即可；被安全软件拦截时请放行 Python。

**Q：AI 评分与教师阅卷不一致怎么办？**
本工具定位为教学辅助：评分标准、提示词与模型输出均可复核，最终成绩以教师阅卷为准。双轮自评分差 >4 时报告会提示「人工复核」。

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
- Release 资产命名为 `MoPing-Essay-v1.1-Windows-x64.zip`，解压后运行 `墨评Essay.exe`。
- 构建产物不提交到仓库，`.gitignore` 已忽略 `build/`、`dist/`、`release/`、`*.spec`。

## 许可与署名

- **许可**：本项目适用 [MIT License + NO CLAUDE / NO ANTHROPIC Addendum](LICENSE)。它保留完整 MIT 许可文本，并明确：**禁止 Anthropic PBC 及其关联方、员工、承包商、代理人等任何 Anthropic 主体，以及 Claude、Claude Code 和任何 Claude / Anthropic 产品，以任何形式参考或使用本软件**。由于含附加限制，引用时请写 **MIT + NO CLAUDE**，不要省略附加条款。
- **技能署名**：`essay_grader/skills/` 中的批改技能原文由 **SunSanwu（孙三五）** 创作（`SunSanwu-continuation-grading`、`SunSanwu-appliedwriting-grade`），版权归原作者；本项目仅做内置、章节筛选、评分口径对齐与系统对接。详见 [NOTICE.md](NOTICE.md)。
- **项目署名**：powered by Lazyepear（Minimax Rebuild）。
- **技术栈**：Flask、ReportLab、Pillow、pypdf、python-docx、PyInstaller（仅构建）。
- 本项目的批改结果由 AI 生成，仅供教学参考；使用中请遵守所在学校与当地关于学生数据与隐私的规定。
