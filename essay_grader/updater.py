# -*- coding: utf-8 -*-
"""自动更新检查：启动时对比 GitHub 最新 Release 与本地版本。

设计原则：
- **只提醒，不自动下载替换**。自动覆盖可执行文件/源码风险太高（断电、杀软误报、
  半截下载都会把可用环境弄坏），这里只做「发现新版本 → 控制台与页面提示 → 给出下载地址」。
- 网络失败、超时、仓库不存在一律静默降级：批改功能完全不依赖本模块。
- 结果缓存到进程内，前端可随时通过 ``GET /api/update`` 读取，不必重复请求 GitHub。
- 不想联网检查时，设置环境变量 ``ESSAY_NO_UPDATE_CHECK=1`` 即可完全关闭。
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time

import requests

from .config import APP_VERSION

logger = logging.getLogger(__name__)

UPDATE_REPO = "Lazyepear/MoPing-Essay"
RELEASES_API = f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{UPDATE_REPO}/releases"

# 网络参数：启动检查必须「快进快出」，不能拖慢打开页面的速度
CHECK_TIMEOUT = 5.0
# 进程内缓存：成功检查后 30 分钟内不重复请求 GitHub
CACHE_SECONDS = 30 * 60

_lock = threading.Lock()
_state: dict = {
    "checked": False,       # 本进程是否已经完成过一次检查（含失败）
    "ok": False,            # 最近一次检查是否成功
    "has_update": False,    #远端版本是否比本地新
    "current": APP_VERSION,
    "latest": "",
    "release_url": RELEASES_PAGE,
    "release_notes": "",
    "published_at": "",
    "checked_at": 0.0,      # time.time()
    "error": "",
}

_VERSION_RE = re.compile(r"^\s*v?(\d+(?:\.\d+)*)")


def _parse_version(text: str) -> tuple[tuple[int, ...], str]:
    """'v1.2.0-beta' → ((1, 2, 0), '-beta')；解析失败返回 ((0,), 原文)。"""
    match = _VERSION_RE.match(str(text or ""))
    if not match:
        return (0,), str(text or "")
    numbers = tuple(int(part) for part in match.group(1).split("."))
    suffix = str(text or "")[match.end(1):]
    return numbers, suffix


def is_newer(remote: str, local: str = APP_VERSION) -> bool:
    """比较版本号：远端 > 本地时返回 True。等价或无法解析都视为不更新。"""
    remote_numbers, remote_suffix = _parse_version(remote)
    local_numbers, local_suffix = _parse_version(local)
    if remote_numbers == (0,) and not str(remote or "").strip():
        return False
    if remote_numbers != local_numbers:
        return remote_numbers > local_numbers
    # 数字段相同再看后缀：无后缀 > 预发布（-beta / -rc 之类）
    return (not remote_suffix) and bool(local_suffix)


def _apply_remote(payload: dict) -> None:
    tag = str(payload.get("tag_name") or "").strip()
    latest = tag.lstrip("v") or tag
    _state.update(
        checked=True,
        ok=True,
        has_update=is_newer(latest, APP_VERSION),
        current=APP_VERSION,
        latest=latest,
        release_url=str(payload.get("html_url") or RELEASES_PAGE),
        release_notes=str(payload.get("name") or "").strip(),
        published_at=str(payload.get("published_at") or "").strip(),
        checked_at=time.time(),
        error="",
    )


def _mark_error(message: str) -> None:
    _state.update(checked=True, ok=False, has_update=False, error=str(message), checked_at=time.time())


def check_now(force: bool = False) -> dict:
    """立即请求 GitHub 最新 Release；force=False 时尊重进程内缓存。"""
    with _lock:
        if _state["checked_at"] and not force and time.time() - _state["checked_at"] < CACHE_SECONDS:
            return dict(_state)
        try:
            response = requests.get(
                RELEASES_API,
                timeout=CHECK_TIMEOUT,
                headers={"Accept": "application/vnd.github+json"},
            )
            if response.status_code == 200:
                _apply_remote(response.json())
            else:
                _mark_error(f"GitHub 返回 {response.status_code}")
        except requests.RequestException as exc:
            _mark_error(f"网络不可达：{exc.__class__.__name__}")
        except ValueError as exc:
            _mark_error(f"响应解析失败：{exc}")
        return dict(_state)


def start_background_check() -> None:
    """启动后台线程做一次检查；任何异常都不允许影响主流程。"""
    if os.environ.get("ESSAY_NO_UPDATE_CHECK", "").strip() in {"1", "true", "yes", "on"}:
        logger.info("自动更新检查已通过 ESSAY_NO_UPDATE_CHECK 关闭")
        _state.update(checked=True, ok=False, error="已禁用更新检查")
        return

    def _worker() -> None:
        try:
            state = check_now(force=True)
            if state.get("ok") and state.get("has_update"):
                logger.info(
                    "发现新版本：v%s（当前 v%s），下载地址：%s",
                    state.get("latest"), APP_VERSION, state.get("release_url"),
                )
        except Exception:  # noqa: BLE001 - 更新检查绝不能弄崩程序
            logger.debug("更新检查线程异常", exc_info=True)

    threading.Thread(target=_worker, name="update-check", daemon=True).start()


def public_state() -> dict:
    """给 /api/update 使用的对外状态（永远可 JSON 序列化）。"""
    with _lock:
        return dict(_state)
