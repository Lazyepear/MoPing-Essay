# -*- coding: utf-8 -*-
"""通用文本处理工具。"""
from __future__ import annotations

import hashlib
import os
import re

WORD_RE = re.compile(r"[A-Za-z]+(?:['’\-][A-Za-z]+)*|\d+(?:[.,]\d+)*")
_ILLEGAL_FILENAME = re.compile(r'[\\/:*?"<>|\r\n\t]+')
_SPACE_RE = re.compile(r"[ \t\u3000]+")


def count_words(text: str) -> int:
    """统计英文词数（连字符/撇号算一个词，数字串算一个词）。"""
    return len(WORD_RE.findall(text or ""))


def normalize_text(text: str) -> str:
    """统一换行、去行尾空白、压缩连续空行。"""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [_SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    joined = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", joined).strip()


def student_key(text: str) -> str:
    """以作文正文生成稳定的学生缓存键。"""
    digest = hashlib.md5(normalize_text(text).encode("utf-8")).hexdigest()
    return digest[:12]


_DEFAULT_WORD_TARGET = {"小作文": 80, "读后续写": 150}
_WORD_REQUIREMENT_RE = re.compile(r"(\d{2,3})\s*(?:个)?词")


def word_target(essay_type: str, *texts: str) -> tuple[int, int, int]:
    """返回 ``(目标词数, 下限, 上限)``。

    优先从题目/写作要求里解析「N 词左右」，解析不到时按题型给默认值，
    避免与小作文 Issue.txt 的实际词数要求打架。
    """
    target = _DEFAULT_WORD_TARGET.get(essay_type, 150)
    for text in texts:
        match = _WORD_REQUIREMENT_RE.search(str(text or ""))
        if match and 40 <= int(match.group(1)) <= 400:
            target = int(match.group(1))
            break
    return target, int(round(target * 0.95)), int(round(target * 1.17))


def safe_filename(name: str, fallback: str = "未命名") -> str:
    """去掉文件名非法字符，限制长度。"""
    cleaned = _ILLEGAL_FILENAME.sub("", str(name or "")).strip().strip(".")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        cleaned = fallback
    return cleaned[:60]


_NAME_SPLIT_RE = re.compile(r"[\s_\-—–·.]+")
_NAME_PREFIX_RE = re.compile(r"^(姓名|学生|名字|name)[:：\s]*", re.I)
_NUMERIC_RE = re.compile(r"^\d+(?:[.,]\d+)?\s*(分)?$")
_HAS_DIGIT_RE = re.compile(r"\d")
_GENERIC_STEMS = {"img", "dsc", "dcim", "pxl", "photo", "image", "scan", "screenshot", "微信图片"}


def name_from_filename(filename: str) -> str:
    """从上传文件名推测学生姓名。

    支持常见命名：``李宛芸.png``、``22_李宛芸_2024001(1).jpg``、
    ``李宛芸_1.jpg``；纯数字（分数/学号）与相机默认名不作为姓名。
    """
    stem = os.path.splitext(os.path.basename(str(filename or "")))[0]
    stem = re.sub(r"[（(]\s*\d*\s*[)）]", " ", stem).strip()
    if not stem:
        return ""

    segments = [seg.strip() for seg in _NAME_SPLIT_RE.split(stem) if seg.strip()]
    if not segments:
        return ""

    candidates = [seg for seg in segments if not _HAS_DIGIT_RE.search(seg)]
    if not candidates:
        return ""
    # 3 段及以上常见格式「分数_姓名_学号」：姓名通常在第 2 段
    name = ""
    if len(segments) >= 3 and not _HAS_DIGIT_RE.search(segments[1]):
        name = segments[1]
    elif len(segments) == 2 and _NUMERIC_RE.match(segments[0]):
        name = segments[1]
    else:
        name = candidates[0]

    name = _NAME_PREFIX_RE.sub("", name).strip()
    if not name or name.lower() in _GENERIC_STEMS or _NUMERIC_RE.match(name):
        return ""
    return name[:20]


def ensure_dir(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


def paragraph_list(text: str) -> list[str]:
    return [block.strip() for block in re.split(r"\n\s*\n", text or "") if block.strip()]


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    text = str(text or "")
    if len(text) <= limit:
        return text
    return text[: max(0, limit - len(suffix))] + suffix


_OPENING_PREFIX_RE = re.compile(r"^\s*(?:[-*•]\s*)?(?:第[一二三四五六七八九十\d]+段(?:的)?开头(?:语)?\s*[：:]\s*)?")


def parse_given_openings(text: str) -> list[str]:
    """把 Issue.txt 里的开头语段落解析成句子列表。"""
    out: list[str] = []
    for raw in (text or "").splitlines():
        line = _OPENING_PREFIX_RE.sub("", raw).strip().strip('"“”')
        if len(line) >= 12 and re.search(r"[A-Za-z]", line):
            out.append(line)
    return out


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _tokens(text: str) -> list[str]:
    return re.findall(r"\S+", text)


def _token_key(token: str) -> str:
    """把片段压成可比较的词形（忽略大小写与标点）。"""
    return re.sub(r"[^a-z0-9']+", "", token.lower())


def _drop_leading_tokens(text: str, count: int) -> str:
    """去掉开头 ``count`` 个以空白分隔的片段，返回剩余正文。"""
    if count <= 0:
        return text.strip()
    for index, match in enumerate(re.finditer(r"\S+", text)):
        if index == count - 1:
            return text[match.end():].lstrip()
    return ""


def _capitalize_first(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def enforce_openings(polished: str, openings: list[str]) -> str:
    """确保润色后全文的每段以给定开头语逐字开头。

    模型经常顺手把开头语改写得更好，但考场要求是原样照抄，这里做一次确定性校正：
    - 段落已以开头语开头 → 不动；
    - 段落开头与开头语开头逐词重合（后半句被改写）→ 用开头语替换重合的那几个词；
      若模型把开头语改写成独立的一句，则整句替换，避免重复开头语或丢失正文；
    - 段落与开头语无关（漏写）→ 在段首补上开头语。
    """
    if not polished or not openings:
        return polished
    paragraphs = [p.strip() for p in polished.split("\n") if p.strip()]
    fixed: list[str] = []
    for index, paragraph in enumerate(paragraphs):
        if index >= len(openings):
            fixed.append(paragraph)
            continue
        opening = openings[index].strip()
        opening_tokens = _tokens(opening)
        if not opening_tokens:
            fixed.append(paragraph)
            continue
        para_tokens = _tokens(paragraph)
        if len(para_tokens) >= len(opening_tokens) and all(
            _token_key(p) == _token_key(o) for p, o in zip(para_tokens, opening_tokens)
        ):
            fixed.append(paragraph)
            continue

        common = 0
        for para_token, opening_token in zip(para_tokens, opening_tokens):
            if not _token_key(para_token) or _token_key(para_token) != _token_key(opening_token):
                break
            common += 1
        if common == 0:
            fixed.append(opening + " " + paragraph)
            continue

        first_sentence = _SENTENCE_SPLIT_RE.split(paragraph, maxsplit=1)[0]
        first_tokens = _tokens(first_sentence)
        replace_count = common
        if (
            len(first_tokens) < len(opening_tokens)
            and len(first_tokens) >= max(2, int(len(opening_tokens) * 0.5))
            and len(first_tokens) < len(para_tokens)
        ):
            replace_count = len(first_tokens)
        rest = _capitalize_first(_drop_leading_tokens(paragraph, replace_count))
        fixed.append(opening + (" " + rest if rest else ""))
    return "\n\n".join(fixed)
