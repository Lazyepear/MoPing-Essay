# -*- coding: utf-8 -*-
"""墨评 Essay —— 英语作文 AI 批改系统。

应用工厂：``create_app()`` 返回配置好的 Flask 实例。
"""
from __future__ import annotations

import logging
import os

from flask import Flask, jsonify

from .config import APP_NAME, APP_VERSION, MAX_IMAGE_BYTES, ROOT_DIR

__all__ = ["create_app", "APP_NAME", "APP_VERSION"]

# 图片以 base64 提交，体积约为原始字节的 4/3，这里留出充足余量。
_MAX_CONTENT_LENGTH = int(MAX_IMAGE_BYTES * 1.6) + 1024 * 1024


def create_app() -> Flask:
    app = Flask(
        __name__,
        template_folder=os.path.join(ROOT_DIR, "templates"),
        static_folder=os.path.join(ROOT_DIR, "static"),
        static_url_path="/static",
    )
    app.config.update(
        JSON_AS_ASCII=False,
        MAX_CONTENT_LENGTH=_MAX_CONTENT_LENGTH,
        TEMPLATES_AUTO_RELOAD=False,
        SEND_FILE_MAX_AGE_DEFAULT=0,
    )
    app.json.ensure_ascii = False

    from .routes import bp

    app.register_blueprint(bp)

    @app.errorhandler(413)
    def payload_too_large(_error):
        return jsonify(success=False, error="上传内容过大，请压缩图片后重试"), 413

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify(success=False, error="请求的资源不存在"), 404

    @app.errorhandler(500)
    def server_error(_error):  # pragma: no cover - 兜底
        return jsonify(success=False, error="服务器内部错误"), 500

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    return app
