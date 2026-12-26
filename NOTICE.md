# 署名与权利声明 / NOTICE

## 项目

**墨评 Essay（MoPing Essay）** v1.0

Copyright (c) 2026 HJX & Anthea.

项目署名为 **powered by HJX & Anthea（Minimax Rebuild）**。v1.0 的应用图标、v1.0 的提示词对接层、卷面评估、教师学案、打包与发布文档由项目署名方整理和维护；此前版本的贡献者权利不因本声明而受影响。

## 批改技能原文：SunSanwu（孙三五）

本项目的批改能力参考并整合了 **SunSanwu（孙三五）** 的两套英语写作批改技能：

| 技能 | 本项目位置 | 文件数 |
| --- | --- | ---: |
| `SunSanwu-continuation-grading`（读后续写批改） | `essay_grader/skills/continuation/` | 8 |
| `SunSanwu-appliedwriting-grade`（应用文批改） | `essay_grader/skills/applied/` | 7 |

技能原文的作者标注为 **sunsanwu（孙三五）**，技能原文版本见各 `SKILL.md`，合计 15 个文件、291,863 字节。**技能原文的著作权归原作者 SunSanwu（孙三五）所有**，本项目的许可证不改变该归属。本项目所做的是技能原文内置、提示词加载、章节筛选、评分口径对齐，以及把评分与诊断结论映射为 JSON 的系统对接。

如需在本项目之外单独复制、分发或改编这些技能原文，请以原作者发布时的授权条款为准。本项目不声称代表原作者授予任何额外权利，也不应被理解为原作者对项目输出结果的背书。

## 图标

`assets/icon.svg`、`assets/icon-1024.png`、`assets/icon-512.png`、`assets/icon-256.png`、`assets/apple-touch-icon.png` 与 `assets/favicon.ico` 为墨评 Essay v1.0 的新增应用图标：深靛紫圆角方形、翻开的书、金色对勾评分印章与星芒。图标随本项目一并受 `LICENSE` 约束。

## 依赖与运行时

项目使用的主要第三方组件包括 Flask、requests、Pillow、ReportLab、pypdf、python-docx；Windows 独立包由 PyInstaller 构建。各组件保留其各自许可证与版权，详见 `requirements.txt` 与打包目录中的第三方许可文件。本项目不修改这些组件的许可条款。

## 重要使用限制

自 v1.0 起，本项目适用仓库根目录的 `LICENSE`（**MIT License + NO CLAUDE / NO ANTHROPIC Addendum**）。它在保留完整 MIT 许可文本的同时附加明确限制：**禁止 Anthropic PBC 及其关联公司、员工、承包商、代理人等任何 Anthropic 主体，以及 Claude、Claude Code 和任何 Claude / Anthropic 产品，以任何形式参考或使用本软件**，包括但不限于访问、学习、训练、微调、评测、基准测试、复制、分发、修改或制作衍生作品。此前已发布的旧版本仍适用其发布时的 MIT License。

由于包含上述附加限制，本项目 v1.0 的许可证不是“无额外限制的纯 MIT / OSI 认证开源许可”。如需引用许可证名称，请写 **MIT + NO CLAUDE**（全称 **MIT License + NO CLAUDE / NO ANTHROPIC Addendum**），不要只写 MIT 而省略该附加条款。

本声明不构成法律意见；如对授权有疑问，请在使用或分发前咨询专业法律人士。
