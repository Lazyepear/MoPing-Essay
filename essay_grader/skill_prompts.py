# -*- coding: utf-8 -*-
"""批改技能提示词：把两个批改 skill 的正文完整拼进系统提示词。

技能原文放在 ``essay_grader/skills/<kind>/``（``continuation`` 读后续写、``applied`` 应用文），
每个文件都是原始 skill 的 markdown。这里只做三件事：

1. 去掉 YAML frontmatter；
2. 去掉与本系统无关的章节（docx/PDF 版式、脚本调用、YAML 评分卡、案例库索引等）；
3. 按顺序拼接并控制总长度——超限时按优先级丢弃可选文档，保证提示词不会撑爆上下文。

技能原文是评分与诊断的唯一真值源；本系统只负责把它的结论映射成 JSON 报告。
"""
from __future__ import annotations

import logging
import os
import re
from functools import lru_cache

logger = logging.getLogger(__name__)

_SKILL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skills")


def _resolve_skill_dir() -> str:
    """开发时取包内目录；PyInstaller 打包后取 _MEIPASS 下的同名数据目录。"""
    if os.path.isdir(_SKILL_DIR):
        return _SKILL_DIR
    try:
        from .config import ROOT_DIR

        packaged = os.path.join(ROOT_DIR, "essay_grader", "skills")
        if os.path.isdir(packaged):
            return packaged
    except Exception:  # noqa: BLE001 - 找不到就按原路径走，_read 会给出告警
        pass
    return _SKILL_DIR

# 单个技能拼进提示词的最大字符数；超限时按 _OPTIONAL 顺序丢弃
MAX_SKILL_CHARS = 180_000

# 技能详略层级：full = 全部文档；core = 只留评分与诊断内核（小上下文模型用）
SKILL_LEVELS = ("full", "core")

# 输出上限只有 6000 token 的小上下文服务商：自动降到 core，避免请求直接失败
SMALL_CONTEXT_PROVIDERS = frozenset({"mimo"})

# 必留文档（评分与诊断内核，丢了就没法批改）
_CORE: dict[str, tuple[str, ...]] = {
    "continuation": ("SKILL.md", "rubric-25.md", "plot-review.md", "opening-check.md"),
    "applied": ("SKILL.md", "rubric.md", "taxonomy.md", "annotation.md"),
}

# 可选文档（超限时按顺序丢弃，越靠前越先丢）
_OPTIONAL: dict[str, tuple[str, ...]] = {
    "continuation": ("theme-pipeline.md", "character-portrayal.md", "error-taxonomy.md", "sentence-patterns.md"),
    "applied": ("expansion.md", "critical.md", "upgrade.md"),
}

# 与本系统无关的章节标题（版式、脚本、目录、YAML 评分卡、案例库等）
_DROP_SECTION_PATTERNS: tuple[str, ...] = (
    r"交付物",
    r"工具",
    r"目录",
    r"文件索引",
    r"与其他 skill 的关系",
    r"批改输出模板建议",
    r"封装为 WorkBuddy Skill",
    r"版式",
    r"流水线",
    r"从零到交付",
    r"定版过程",
    r"附：十六个真题案例速查表",
    r"案例：",
    r"§8 附",
)


def _strip_frontmatter(text: str) -> str:
    if not text.startswith("---"):
        return text
    end = text.find("\n---", 3)
    if end < 0:
        return text
    return text[end + 4:].lstrip("\n")


def _drop_sections(text: str) -> str:
    """按二级标题整段丢弃与本系统无关的章节。"""
    lines = text.split("\n")
    kept: list[str] = []
    skipping = False
    for line in lines:
        match = re.match(r"^(#{1,2})\s+(.+)$", line)
        if match:
            level, title = len(match.group(1)), match.group(2)
            if level <= 2:
                skipping = any(re.search(pattern, title) for pattern in _DROP_SECTION_PATTERNS)
            elif skipping:
                # 三级标题跟着所属二级章节一起丢
                continue
        if not skipping:
            kept.append(line)
    return "\n".join(kept).strip()


def _read(kind: str, filename: str) -> str:
    path = os.path.join(_resolve_skill_dir(), kind, filename)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = handle.read()
    except OSError as exc:  # pragma: no cover - 缺文件时降级运行
        logger.warning("技能文档缺失：%s（%s）", path, exc)
        return ""
    return _drop_sections(_strip_frontmatter(raw))


def resolve_level(provider: str = "", model: str = "", override: str = "") -> str:
    """决定技能详略层级。

    优先级：前端显式选择（``override``）> 环境变量 ``ESSAY_SKILL_LEVEL``（full / core）
    > 小上下文服务商自动降级 > full。
    """
    choice = str(override or "").strip().lower()
    if choice in SKILL_LEVELS:
        return choice
    forced = (os.environ.get("ESSAY_SKILL_LEVEL") or "").strip().lower()
    if forced in SKILL_LEVELS:
        return forced
    provider_id = str(provider or "").strip().lower()
    model_id = str(model or "").strip().lower()
    if provider_id in SMALL_CONTEXT_PROVIDERS or model_id.startswith("mimo"):
        return "core"
    return "full"


@lru_cache(maxsize=8)
def skill_text(kind: str, level: str = "full") -> str:
    """返回某个技能拼好的提示词正文（读一次、缓存到进程结束）。"""
    files = tuple(_CORE.get(kind, ()))
    if level != "core":
        files += tuple(_OPTIONAL.get(kind, ()))
    blocks = []
    total = 0
    for filename in files:
        body = _read(kind, filename)
        if not body:
            continue
        block = f"<!-- 技能文档：{filename} -->\n{body}"
        if total + len(block) > MAX_SKILL_CHARS and blocks:
            logger.warning("技能提示词已达上限，丢弃可选文档 %s（%s）", filename, kind)
            continue
        blocks.append(block)
        total += len(block)
    if total > MAX_SKILL_CHARS:
        logger.warning("技能提示词 %s 仍超上限（%d 字符），可能影响长上下文模型的稳定性", kind, total)
    logger.info("技能提示词 %s/%s：%d 字符，%d 个文档", kind, level, total, len(blocks))
    return "\n\n".join(blocks)
