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
import tempfile
from dataclasses import dataclass
from datetime import datetime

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


def _decode_text(raw: bytes) -> str:
    """解码 Issue.txt 字节：优先 UTF-8（自动去掉 BOM），其次 GB18030（旧版记事本 ANSI）。"""
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _read_issue_file(path: str) -> str:
    with open(path, "rb") as handle:
        return _decode_text(handle.read())


def load_issue_info(essay_type: str = "读后续写") -> IssueInfo:
    """解析 Issue.txt，返回题目与要求。"""
    essay_dir = get_essay_dir(essay_type)
    issue_path = os.path.join(essay_dir, "Issue.txt")
    if not os.path.isfile(issue_path):
        logger.warning("Issue.txt 不存在: %s", issue_path)
        return IssueInfo()
    try:
        text = _read_issue_file(issue_path)
    except OSError as exc:
        logger.warning("读取 Issue.txt 失败: %s", exc)
        return IssueInfo()

    sections: dict[str, str] = {}
    preamble_lines: list[str] = []
    current_key: str | None = None
    current_lines: list[str] = []

    for line in text.split("\n"):
        # 兼容「## 标题」与「##标题」（不带空格），但不要把「### 小标题」当成二级分段
        match = re.match(r"^##(?!#)\s*(.+)", line)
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


def issue_updated_at(essay_type: str) -> str:
    """Issue.txt 最近修改时间（YYYY-MM-DD HH:MM:SS）；文件不存在时返回空串。"""
    path = issue_file_path(essay_type)
    try:
        return datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M:%S")
    except OSError:
        return ""


def read_issue_text(essay_type: str) -> tuple[str, str]:
    """读取 Issue.txt 原文，返回 ``(内容, 绝对路径)``；文件不存在时内容为空串。

    读取时自动兼容 UTF-8（含 BOM）与 GB18030，返回文本已去掉 BOM。
    """
    path = issue_file_path(essay_type)
    if not os.path.isfile(path):
        return "", path
    return _read_issue_file(path), path


def save_issue_text(essay_type: str, content: str) -> dict:
    """把内容原子写入对应作文类型的 Issue.txt，返回写入信息。

    写入逻辑：
    - 统一按 UTF-8（无 BOM）+ LF 换行保存，避免 Windows 记事本混入 CRLF 或 BOM；
    - 先写同目录临时文件再 ``os.replace`` 原子替换，写入中途失败不会留下半截文件；
    - 目录不存在时自动创建（例如 train/Applied_Writing 被误删）。
    """
    path = issue_file_path(essay_type)
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    text = str(content or "").replace("\r\n", "\n").replace("\r", "\n")
    handle, temp_path = tempfile.mkstemp(prefix=".issue-", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(temp_path, path)
    except Exception:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise
    stat = os.stat(path)
    return {
        "path": path,
        "bytes": stat.st_size,
        "chars": len(text),
        "updated_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
    }
