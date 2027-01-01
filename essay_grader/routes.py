# -*- coding: utf-8 -*-
"""Flask 路由。"""
from __future__ import annotations

import io
import logging
import os
import re
import subprocess
import sys
import zipfile
from urllib.parse import unquote, urlparse

from flask import Blueprint, jsonify, render_template, request, send_file

from . import config, grading, teacher, train_loader, updater
from .rubrics import public_rubrics

logger = logging.getLogger(__name__)

bp = Blueprint("main", __name__)

_MAX_FILES_IN_ZIP = 200

# 文本类输入的上限：防止超长内容把提示词撑爆（费用与超时风险）
_MAX_ESSAY_CHARS = 20000
_MAX_EXTRA_PROMPT_CHARS = 2000
_MAX_NAME_CHARS = 60
# Issue.txt 在线编辑的内容上限（远大于正常题目篇幅，防止误粘贴超大文件）
_MAX_ISSUE_CHARS = 200000

# 「打开本地文件/目录」「读写 Issue.txt」这类带副作用的接口只接受本机访问
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


# ---------------------------------------------------------------------------
# 基础页面与配置
# ---------------------------------------------------------------------------


@bp.get("/")
def index():
    return render_template("index.html")


@bp.get("/favicon.ico")
def favicon():
    return ("", 204)


@bp.get("/api/health")
def health():
    return jsonify(
        status="ok",
        app=config.APP_NAME,
        version=config.APP_VERSION,
        output_dir=config.OUTPUT_DIR,
    )


@bp.get("/api/config")
def get_config():
    return jsonify(
        providers=config.PROVIDERS,
        essay_types=config.ESSAY_TYPES,
        rubrics=public_rubrics(),
        max_handout_students=config.MAX_HANDOUT_STUDENTS,
        app_version=config.APP_VERSION,
    )


@bp.get("/api/update")
def update_state():
    """返回自动更新检查结果（启动时的后台检查已缓存，这里只读缓存不重复请求）。"""
    return jsonify(updater.public_state())


# ---------------------------------------------------------------------------
# 批改
# ---------------------------------------------------------------------------


def _payload() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("请求体必须是 JSON 对象")
    return data


def _validate_grading_settings(data: dict) -> None:
    provider = str(data.get("provider") or "").strip()
    provider_config = config.get_provider(provider)
    if not provider_config:
        raise ValueError(f"不支持的服务商：{provider or '未填写'}")
    if not str(data.get("model") or "").strip():
        raise ValueError("请选择或填写批改模型")
    if provider_config.get("needs_api_key") and not str(data.get("api_key") or "").strip():
        raise ValueError(f"{provider_config.get('name')} 需要填写 API Key")
    if provider_config.get("needs_base_url") and not str(data.get("base_url") or "").strip():
        raise ValueError(f"{provider_config.get('name')} 必须填写 Base URL（OpenAI 兼容地址）")


def _validate_text_lengths(data: dict) -> None:
    """限制文本类字段长度，避免超长输入撑爆提示词。"""
    limits = (
        ("essay", _MAX_ESSAY_CHARS, "作文文本过长"),
        ("extra_prompt", _MAX_EXTRA_PROMPT_CHARS, "补充要求过长"),
        ("student_name", _MAX_NAME_CHARS, "学生姓名过长"),
    )
    for field, limit, message in limits:
        value = data.get(field)
        if isinstance(value, str) and len(value) > limit:
            raise ValueError(f"{message}（最多 {limit} 个字符，当前 {len(value)} 个）")


@bp.post("/api/grade")
def grade():
    try:
        data = _payload()
        _validate_grading_settings(data)
        _validate_text_lengths(data)
        mode = str(data.get("mode") or "traditional").strip().lower()
        if mode not in ("traditional", "innovative"):
            raise ValueError("未知的批改模式")
        if mode == "innovative":
            try:
                normalized_type = config.normalize_essay_type(str(data.get("essay_type") or ""))
            except ValueError:
                normalized_type = ""
            if normalized_type != "小作文":
                raise ValueError("创新模式仅适用于小作文；读后续写请使用常规批改")
        result = grading.grade_essay(
            essay_type=str(data.get("essay_type") or ""),
            rubric=str(data.get("rubric") or "gaokao"),
            student_name=str(data.get("student_name") or ""),
            essay_text=str(data.get("essay") or ""),
            image=str(data.get("image") or ""),
            filename=str(data.get("filename") or ""),
            scoring_enabled=bool(data.get("scoring_enabled", True)),
            extra_prompt=str(data.get("extra_prompt") or ""),
            provider=str(data.get("provider") or ""),
            model=str(data.get("model") or ""),
            api_key=str(data.get("api_key") or ""),
            deepseek_api_key=str(data.get("deepseek_api_key") or ""),
            base_url=str(data.get("base_url") or ""),
            thinking_enabled=bool(data.get("thinking_enabled", True)),
            save_pdf=bool(data.get("save_pdf", True)),
            web_corpus=bool(data.get("web_corpus", True)),
            mode=mode,
            handwriting_strict=bool(data.get("handwriting_strict", True)),
            word_count_eval=bool(data.get("word_count_eval", False)),
            skill_level=str(data.get("skill_level") or ""),
        )
        return jsonify(result)
    except ValueError as exc:
        return jsonify(success=False, error=str(exc)), 400
    except grading.GradeError as exc:
        return (
            jsonify(success=False, error=str(exc), pipeline_steps=exc.steps),
            400,
        )
    except Exception:  # noqa: BLE001
        logger.exception("批改接口内部错误")
        return jsonify(success=False, error="服务器内部错误，详情见服务日志"), 500


@bp.post("/api/teacher-handout")
def teacher_handout():
    try:
        data = _payload()
        _validate_grading_settings(data)
        students = data.get("students")
        if not isinstance(students, list):
            raise ValueError("students 必须是数组")
        result = teacher.generate_handout(
            students=[item for item in students if isinstance(item, dict)],
            essay_type=str(data.get("essay_type") or ""),
            rubric=str(data.get("rubric") or "gaokao"),
            provider=str(data.get("provider") or ""),
            model=str(data.get("model") or ""),
            api_key=str(data.get("api_key") or ""),
            base_url=str(data.get("base_url") or ""),
            thinking_enabled=bool(data.get("thinking_enabled", True)),
            save_pdf=bool(data.get("save_pdf", True)),
        )
        return jsonify(result)
    except ValueError as exc:
        return jsonify(success=False, error=str(exc)), 400
    except teacher.HandoutError as exc:
        return jsonify(success=False, error=str(exc)), 400
    except Exception:  # noqa: BLE001
        logger.exception("教师学案接口内部错误")
        return jsonify(success=False, error="服务器内部错误，详情见服务日志"), 500


# ---------------------------------------------------------------------------
# 报告文件
# ---------------------------------------------------------------------------


def _safe_report_path(relative: str) -> str:
    raw = unquote(str(relative or "")).replace("\\", "/").lstrip("/")
    if not raw:
        raise ValueError("文件路径为空")
    base = os.path.realpath(config.OUTPUT_DIR)
    target = os.path.realpath(os.path.join(base, raw))
    try:
        common = os.path.commonpath([base, target])
    except ValueError as exc:
        raise ValueError("非法文件路径") from exc
    if os.path.normcase(common) != os.path.normcase(base):
        raise ValueError("非法文件路径")
    return target


def _safe_arcname(relative: str) -> str:
    """把请求里的相对路径规范成安全的 ZIP 条目名。

    目标文件本身已被 :func:`_safe_report_path` 限制在输出目录内，但条目名仍可能带
    ``..``（例如 ``a/../b.pdf``）。解压方若不做校验就会写到目录之外，这里直接规范化并拒绝。
    """
    name = unquote(str(relative or "")).replace("\\", "/").strip()
    if not name:
        raise ValueError("文件路径为空")
    normalized = os.path.normpath(name).replace("\\", "/")
    if (
        normalized in (".", "..")
        or normalized.startswith("/")
        or normalized.startswith("../")
        or re.match(r"^[A-Za-z]:", normalized)
    ):
        raise ValueError("非法文件路径")
    return normalized


@bp.get("/api/reports/<path:filename>")
def get_report(filename: str):
    try:
        target = _safe_report_path(filename)
    except ValueError as exc:
        return jsonify(success=False, error=str(exc)), 400
    if not target.lower().endswith(".pdf"):
        return jsonify(success=False, error="只允许读取 PDF 报告"), 400
    if not os.path.isfile(target):
        return jsonify(success=False, error="文件不存在或已被移动"), 404
    return send_file(
        target,
        mimetype="application/pdf",
        as_attachment=False,
        download_name=os.path.basename(target),
        max_age=0,
    )


@bp.get("/api/reports/zip")
def zip_reports():
    # 重复参数 files=a&files=b：路径里带逗号也不会被拆错
    candidates = [item for item in request.args.getlist("files") if item.strip()][:_MAX_FILES_IN_ZIP]
    if not candidates:
        return jsonify(success=False, error="未提供要打包的文件列表"), 400
    entries: list[tuple[str, str]] = []
    used_names: set[str] = set()
    for candidate in candidates:
        try:
            target = _safe_report_path(candidate)
            arcname = _safe_arcname(candidate)
        except ValueError:
            continue
        if not os.path.isfile(target):
            continue
        # 同一份报告被重复勾选时，条目名加序号，避免 ZIP 里出现重名条目
        unique = arcname
        counter = 2
        while unique in used_names:
            stem, extension = os.path.splitext(arcname)
            unique = f"{stem}_{counter}{extension}"
            counter += 1
        used_names.add(unique)
        entries.append((target, unique))
    if not entries:
        return jsonify(success=False, error="没有可打包的 PDF 文件，请先生成报告"), 404

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for target, arcname in entries:
            archive.write(target, arcname=arcname)
    buffer.seek(0)
    return send_file(
        buffer,
        mimetype="application/zip",
        as_attachment=True,
        download_name="墨评Essay-批改报告.zip",
        max_age=0,
    )


# ---------------------------------------------------------------------------
# 打开本地资源
# ---------------------------------------------------------------------------


def _open_path(path: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def _is_local_request() -> bool:
    """判断请求是否来自本机页面。

    ``/api/open-issue``、``/api/open-output``、``/api/issue`` 会在本机打开文件/目录或读写
    ``train`` 下的 Issue.txt，任何网页都能用 ``<img>`` 或表单跨站触发。这里拦掉两类来源：
    - 跨站请求（浏览器会带 ``Sec-Fetch-Site: cross-site`` 或外站 ``Origin``）；
    - DNS 重绑定（``Host`` 变成外部域名，却解析到 127.0.0.1）。
    不带这些头的本机脚本（curl、测试客户端）保持原有行为。
    """
    if request.headers.get("Sec-Fetch-Site", "").strip().lower() == "cross-site":
        return False
    origin = (request.headers.get("Origin") or "").strip()
    if origin and origin.lower() != "null":
        host = (urlparse(origin).hostname or "").lower()
        if host not in _LOCAL_HOSTS:
            return False
    host = (request.host or "").strip()
    if host.startswith("["):  # IPv6 写法：[::1]:5000
        host = host[1:].split("]", 1)[0]
    else:
        host = host.split(":", 1)[0]
    return not host or host.lower() in _LOCAL_HOSTS


def _display_path(path: str) -> str:
    """项目内路径转成前端展示用的相对路径（统一用 /）。"""
    try:
        relative = os.path.relpath(path, config.ROOT_DIR)
    except ValueError:
        return path.replace("\\", "/")
    return relative.replace("\\", "/")


@bp.get("/api/issue")
def get_issue():
    """读取当前作文类型对应的 Issue.txt 原文，供前端编辑框载入。"""
    if not _is_local_request():
        return jsonify(ok=False, error="仅允许从本机页面读取 Issue.txt"), 403
    essay_type = request.args.get("essay_type", "")
    try:
        normalized = config.normalize_essay_type(essay_type)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    path = train_loader.issue_file_path(normalized)
    exists = os.path.isfile(path)
    try:
        content, _ = train_loader.read_issue_text(normalized)
    except OSError as exc:
        logger.warning("读取 Issue.txt 失败：%s", exc)
        return jsonify(ok=False, error=f"读取 Issue.txt 失败：{exc}", path=path), 500
    return jsonify(
        ok=True,
        essay_type=normalized,
        path=path,
        rel_path=_display_path(path),
        exists=exists,
        content=content,
        chars=len(content),
        updated_at=train_loader.issue_updated_at(normalized),
    )


@bp.post("/api/issue")
def save_issue():
    """把前端编辑的内容持久化写入 train/<作文类型>/Issue.txt（原子替换）。"""
    if not _is_local_request():
        return jsonify(ok=False, error="仅允许从本机页面保存 Issue.txt"), 403
    try:
        data = _payload()
        normalized = config.normalize_essay_type(str(data.get("essay_type") or ""))
        content = data.get("content")
        if not isinstance(content, str):
            raise ValueError("content 必须是字符串")
        if len(content) > _MAX_ISSUE_CHARS:
            raise ValueError(
                f"Issue.txt 内容过长（最多 {_MAX_ISSUE_CHARS} 个字符，当前 {len(content)} 个）"
            )
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    try:
        info = train_loader.save_issue_text(normalized, content)
    except OSError as exc:
        logger.warning("写入 Issue.txt 失败：%s", exc)
        return jsonify(ok=False, error=f"写入 Issue.txt 失败：{exc}"), 500
    return jsonify(
        ok=True,
        essay_type=normalized,
        rel_path=_display_path(info["path"]),
        **info,
    )


@bp.get("/api/open-issue")
def open_issue():
    if not _is_local_request():
        return jsonify(ok=False, error="仅允许从本机页面打开 Issue.txt"), 403
    essay_type = request.args.get("essay_type", "")
    try:
        normalized = config.normalize_essay_type(essay_type)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    path = train_loader.issue_file_path(normalized)
    if not os.path.isfile(path):
        return jsonify(ok=False, error=f"未找到 {normalized} 的 Issue.txt"), 404
    try:
        _open_path(path)
    except Exception as exc:  # noqa: BLE001
        logger.warning("打开 Issue.txt 失败：%s", exc)
        return jsonify(ok=False, error=f"无法打开文件：{exc}", path=path), 500
    return jsonify(ok=True, path=path)


@bp.get("/api/open-output")
def open_output():
    if not _is_local_request():
        return jsonify(ok=False, error="仅允许从本机页面打开输出目录"), 403
    directory = config.OUTPUT_DIR
    try:
        os.makedirs(directory, exist_ok=True)
        _open_path(directory)
    except Exception as exc:  # noqa: BLE001
        logger.warning("打开输出目录失败：%s", exc)
        return jsonify(ok=False, error=f"无法打开输出目录：{exc}", path=directory), 500
    return jsonify(ok=True, path=directory)
