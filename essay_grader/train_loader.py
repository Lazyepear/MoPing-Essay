# -*- coding: utf-8 -*-
"""train 文件夹：题目、写作要求与额外批改要求加载。

目录结构::

    train/
      Continuous_Writing/Issue.txt   # 读后续写
      Applied_Writing/Issue.txt      # 小作文

Issue.txt 用 ``## 标题`` 分段，区块标题兼容“前文材料 / 写作要求 /
已给开头语 / 评分标准 / 重点批改维度”等写法。
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass

from .config import ESSAY_TYPE_DIRS, TRAIN_DIR

logger = logging.getLogger(__name__)

SUPPORTED_EXTS = {".txt", ".md", ".docx"}


@dataclass
class IssueInfo:
    prompt_text: str = ""
    requirements: str = ""
    given_openings: str = ""
    scoring_criteria: str = ""
    grading_dimensions: str = ""

    def is_empty(self) -> bool:
        return not any(
            (self.prompt_text, self.requirements, self.given_openings,
             self.scoring_criteria, self.grading_dimensions)
        )


def get_essay_dir(essay_type: str) -> str:
    """返回作文类型对应的 train 子目录。"""
    sub_dir = ESSAY_TYPE_DIRS.get(essay_type, "Continuous_Writing")
    return os.path.join(TRAIN_DIR, sub_dir)


def load_issue_info(essay_type: str = "读后续写") -> IssueInfo:
    """解析 Issue.txt，返回题目与要求。"""
    essay_dir = get_essay_dir(essay_type)
    issue_path = os.path.join(essay_dir, "Issue.txt")
    if not os.path.isfile(issue_path):
        logger.warning("Issue.txt 不存在: %s", issue_path)
        return IssueInfo()
    try:
        with open(issue_path, "r", encoding="utf-8", errors="ignore") as handle:
            text = handle.read()
    except OSError as exc:
        logger.warning("读取 Issue.txt 失败: %s", exc)
        return IssueInfo()

    sections: dict[str, str] = {}
    preamble_lines: list[str] = []
    current_key: str | None = None
    current_lines: list[str] = []

    for line in text.split("\n"):
        match = re.match(r"^##\s+(.+)", line)
        if match:
            if current_key:
                sections[current_key] = "\n".join(current_lines).strip()
            else:
                preamble_lines = current_lines
            current_key = match.group(1).strip()
            current_lines = []
        else:
            current_lines.append(line)
    if current_key:
        sections[current_key] = "\n".join(current_lines).strip()
    else:
        preamble_lines = current_lines

    info = IssueInfo()
    for key, value in sections.items():
        if ("前文" in key or "原文" in key or "材料" in key
                or key.startswith("作文题目") or "写作任务" in key or key == "题目"):
            info.prompt_text = value
        elif "写作要求" in key or ("要求" in key and "写作" in key):
            info.requirements = value
        elif "开头语" in key or "开头" in key:
            info.given_openings = value
        elif "评分标准" in key or "评分" in key:
            info.scoring_criteria = value
        elif "重点批改" in key or "批改维度" in key or "重点" in key:
            info.grading_dimensions = value

    preamble_text = "\n".join(preamble_lines).strip()
    if preamble_text:
        info.prompt_text = (
            preamble_text if not info.prompt_text
            else f"{preamble_text}\n\n{info.prompt_text}"
        )

    if text.strip() and info.is_empty():
        logger.warning("Issue.txt 未识别到标准标题段，整篇作为题目材料")
        info.prompt_text = text.strip()

    logger.info(
        "[%s] Issue.txt 解析: prompt=%d requirements=%d openings=%d criteria=%d dimensions=%d",
        essay_type, len(info.prompt_text), len(info.requirements),
        len(info.given_openings), len(info.scoring_criteria),
        len(info.grading_dimensions),
    )
    return info


def load_train_requirements(essay_type: str = "读后续写") -> tuple[str, list[str]]:
    """读取 Issue.txt 之外的所有批改要求文件，合并为文本。"""
    essay_dir = get_essay_dir(essay_type)
    if not os.path.isdir(essay_dir):
        logger.warning("train 子目录不存在: %s", essay_dir)
        return "", []

    contents: list[str] = []
    files: list[str] = []
    for filename in sorted(os.listdir(essay_dir)):
        ext = os.path.splitext(filename)[1].lower()
        if ext not in SUPPORTED_EXTS or filename.lower() == "issue.txt":
            continue
        path = os.path.join(essay_dir, filename)
        try:
            if ext == ".docx":
                try:
                    from docx import Document  # type: ignore

                    document = Document(path)
                    chunk = "\n".join(p.text for p in document.paragraphs if p.text.strip())
                except ImportError:
                    logger.warning("未安装 python-docx，跳过 %s", filename)
                    continue
            else:
                with open(path, "r", encoding="utf-8", errors="ignore") as handle:
                    chunk = handle.read()
            if chunk.strip():
                contents.append(f"===== {filename} =====\n{chunk.strip()}")
                files.append(filename)
        except Exception as exc:  # noqa: BLE001 - 单个文件失败不应中断整体
            logger.warning("读取 train 文件 %s 失败: %s", filename, exc)

    logger.info("[%s] 额外批改要求文件: %s", essay_type, files)
    return "\n\n".join(contents), files


def issue_file_path(essay_type: str) -> str:
    """Issue.txt 绝对路径（用于“打开 Issue.txt”）。"""
    return os.path.join(get_essay_dir(essay_type), "Issue.txt")
