# -*- coding: utf-8 -*-
"""全局配置：路径、服务商、作文类型与运行常量。

本模块只依赖标准库，供其余模块导入。
"""
from __future__ import annotations

import os
import sys

APP_NAME = "墨评 Essay"
APP_VERSION = "1.1.0"

# ---------------------------------------------------------------------------
# 路径
# ---------------------------------------------------------------------------


def _resource_root() -> str:
    """资源根目录：开发时为项目目录，PyInstaller 打包后为 _MEIPASS。"""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _output_root() -> str:
    """生成文件（PDF）根目录：打包后放在可执行文件旁，开发时放在项目 res/。"""
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), "res")
    return os.path.join(_resource_root(), "res")


ROOT_DIR = _resource_root()
TRAIN_DIR = os.path.join(ROOT_DIR, "train")
OUTPUT_DIR = _output_root()

# 作文类型 → train 子目录
ESSAY_TYPE_DIRS = {
    "读后续写": "Continuous_Writing",
    "小作文": "Applied_Writing",
}

# 单张答题卡图片的大小上限
MAX_IMAGE_BYTES = 20 * 1024 * 1024

# ---------------------------------------------------------------------------
# 卷面评估（衡水体标准）
# ---------------------------------------------------------------------------

# 五个维度，每项 0–10 分；顺序即报告与评分表中的展示顺序
HANDWRITING_KEYS = ("slant", "spacing", "size", "roundness", "corrections")
HANDWRITING_LABELS = {
    "slant": "倾斜度",
    "spacing": "间隔",
    "size": "字体大小",
    "roundness": "圆润度",
    "corrections": "卷面涂改",
}

# 书写加减分规则：五维平均分 > 8.5 加 2 分，< 7.5 扣 2 分，其余不加分不扣分
HANDWRITING_BONUS_THRESHOLD = 8.5
HANDWRITING_PENALTY_THRESHOLD = 7.5
HANDWRITING_BONUS = 2
HANDWRITING_PENALTY = -2


def handwriting_adjustment_for(average: float) -> int:
    """卷面五维平均分 → 书写加减分（后端统一计算，模型不得自行给值）。"""
    try:
        value = float(average)
    except (TypeError, ValueError):
        return 0
    if value <= 0:
        # 五项全 0 表示图片里没有手写信息，不参与加减分
        return 0
    if value > HANDWRITING_BONUS_THRESHOLD:
        return HANDWRITING_BONUS
    if value < HANDWRITING_PENALTY_THRESHOLD:
        return HANDWRITING_PENALTY
    return 0

# ---------------------------------------------------------------------------
# 服务商
# ---------------------------------------------------------------------------
# needs_base_url 为 True 的服务商（自定义中转站、本地服务）由用户在前端填写 Base URL，
# 其余服务商使用这里固定的官方地址。
# 每个服务商字段：id / name / needs_api_key / needs_base_url / base_url / default_model / models。
# model 的 id 是前端提交给后端的内部标识，后端在 ai_client 中映射为真实 API 模型。

PROVIDERS = [
    {
        "id": "deepseek",
        "name": "DeepSeek 官方",
        "needs_api_key": True,
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-v4-pro",
        "models": [
            {"id": "deepseek-v4-pro", "name": "DeepSeek V4 Pro（思考模式）"},
            {"id": "deepseek-flash", "name": "DeepSeek Flash（快速）"},
            {"id": "deepseek-chat", "name": "DeepSeek Chat"},
        ],
    },
    {
        "id": "gemini",
        "name": "Gemini 官方",
        "needs_api_key": True,
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "default_model": "gemini-2.5-flash",
        "models": [
            {"id": "gemini-2.5-flash", "name": "Gemini 2.5 Flash"},
            {"id": "gemini-2.5-pro", "name": "Gemini 2.5 Pro"},
        ],
    },
    {
        "id": "kimi",
        "name": "Kimi 月之暗面",
        "needs_api_key": True,
        "base_url": "https://api.moonshot.cn/v1",
        "default_model": "kimi-k2",
        "models": [
            {"id": "kimi-k2", "name": "Kimi K2"},
        ],
    },
    {
        "id": "grok",
        "name": "Grok xAI",
        "needs_api_key": True,
        "base_url": "https://api.x.ai/v1",
        "default_model": "grok-4",
        "models": [
            {"id": "grok-4", "name": "Grok 4"},
            {"id": "grok-3", "name": "Grok 3"},
        ],
    },
    {
        "id": "qwen",
        "name": "通义千问",
        "needs_api_key": True,
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-max",
        "models": [
            {"id": "qwen-max", "name": "Qwen Max"},
            {"id": "qwen-plus", "name": "Qwen Plus"},
        ],
    },
    {
        "id": "mimo",
        "name": "小米 MiMo",
        "needs_api_key": True,
        "base_url": "https://api.xiaomimimo.com/v1",
        "default_model": "mimo-v2.6-pro",
        "models": [
            {"id": "mimo-v2.6-pro", "name": "MiMo V2.6 Pro"},
        ],
    },
    {
        "id": "cun",
        "name": "中转站 Cun.ai",
        "needs_api_key": True,
        "base_url": "https://api.cun.ai/v1",
        "default_model": "deepseek-pro",
        "models": [
            {"id": "deepseek-pro", "name": "DeepSeek V4 Pro（思考模式）"},
            {"id": "deepseek", "name": "DeepSeek V4.1 Flash"},
            {"id": "gemini", "name": "Gemini 3.5 Flash"},
            {"id": "claude", "name": "Claude Sonnet 5"},
            {"id": "gpt", "name": "GPT-6.1 Sol"},
            {"id": "grok", "name": "Grok 4.7"},
            {"id": "qwen", "name": "Qwen 3.8 Max"},
            {"id": "kimi", "name": "Kimi K3"},
            {"id": "glm", "name": "GLM 5.3"},
        ],
    },
    {
        "id": "custom",
        "name": "自定义中转站",
        "needs_api_key": True,
        "needs_base_url": True,
        "base_url": "",
        "default_model": "",
        "models": [],
    },
    {
        "id": "openrouter",
        "name": "OpenRouter",
        "needs_api_key": True,
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "deepseek/deepseek-chat",
        "models": [
            {"id": "deepseek/deepseek-chat", "name": "DeepSeek Chat"},
            {"id": "google/gemini-2.5-flash", "name": "Gemini 2.5 Flash"},
            {"id": "anthropic/claude-sonnet-4.5", "name": "Claude Sonnet 4.5"},
            {"id": "x-ai/grok-4", "name": "Grok 4"},
            {"id": "qwen/qwen-max", "name": "Qwen Max"},
            {"id": "moonshotai/kimi-k2", "name": "Kimi K2"},
        ],
    },
    {
        "id": "local",
        "name": "本地 / 自定义 OpenAI 兼容",
        "needs_api_key": False,
        "needs_base_url": True,
        "base_url": "http://localhost:11434/v1",
        "default_model": "",
        "models": [],
    },
]

PROVIDER_MAP = {provider["id"]: provider for provider in PROVIDERS}

ESSAY_TYPES = [
    {"id": "读后续写", "name": "读后续写"},
    {"id": "小作文", "name": "小作文"},
]

# 教师学案一次最多处理的学生数（避免提示词过长）；超过 COMPACT_HANDOUT_ABOVE 后
# 每名学生的摘要自动压缩成「分数 + 书写 + 前几条错误 + 一句备注」，大班也能一次生成。
MAX_HANDOUT_STUDENTS = 120
COMPACT_HANDOUT_ABOVE = 60

# 内存缓存上限
TEACHER_CACHE_LIMIT = 50


def get_provider(provider_id: str) -> dict | None:
    """按 id 取服务商配置（返回原对象，调用方只读）。"""
    return PROVIDER_MAP.get(str(provider_id or "").strip())


def output_display_path(relative_or_absolute: str) -> str:
    """把输出目录内的路径转成前端展示用的短路径（统一用 /）。"""
    path = str(relative_or_absolute or "")
    if os.path.isabs(path):
        try:
            path = os.path.relpath(path, OUTPUT_DIR)
        except ValueError:
            return path.replace("\\", "/")
    return path.replace("\\", "/")


def normalize_essay_type(value: str) -> str:
    """把作文类型规范为中文键；未知值抛 ValueError。"""
    text = str(value or "").strip()
    aliases = {
        "读后续写": "读后续写",
        "续写": "读后续写",
        "continuous": "读后续写",
        "continuous_writing": "读后续写",
        "小作文": "小作文",
        "应用文": "小作文",
        "applied": "小作文",
        "applied_writing": "小作文",
    }
    key = aliases.get(text.lower()) or aliases.get(text)
    if not key:
        raise ValueError(f"不支持的作文类型：{value!r}")
    return key
