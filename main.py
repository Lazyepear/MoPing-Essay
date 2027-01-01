# -*- coding: utf-8 -*-
"""墨评 Essay 启动入口：选择空闲端口并自动打开浏览器。"""
from __future__ import annotations

import os
import sys
import threading
import webbrowser

from werkzeug.serving import make_server

from essay_grader import APP_NAME, APP_VERSION, create_app
from essay_grader.updater import start_background_check

HOST = "127.0.0.1"
PORT_RANGE = range(5000, 5100)


def open_browser(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001 - 打不开浏览器不影响服务运行
        pass


def _bind_server(app):
    """在 5000-5099 里挑一个能真正绑定成功的端口。

    直接用 ``make_server`` 绑定再启动，避免「探测时空闲、真正启动时已被占用」的竞态。
    """
    for port in PORT_RANGE:
        try:
            return make_server(HOST, port, app, threaded=True)
        except OSError:
            continue
    raise RuntimeError("5000-5099 端口全部被占用，请先关闭其他程序后重试")


def main() -> None:
    app = create_app()

    server = _bind_server(app)
    port = server.server_port
    url = f"http://{HOST}:{port}"

    print("=" * 58)
    print(f"  {APP_NAME}  v{APP_VERSION}")
    print(f"  服务地址：{url}")
    print("  关闭本窗口即可退出程序")
    print("=" * 58)

    # 自动更新检查：后台线程请求 GitHub 最新 Release，有新版本时在控制台与页面提示。
    # 可用 ESSAY_NO_UPDATE_CHECK=1 关闭；网络不通时静默跳过，不影响任何功能。
    start_background_check()

    # 桌面使用默认自动打开；设置 ESSAY_NO_BROWSER=1 可供本地检查或自动化启动。
    if os.environ.get("ESSAY_NO_BROWSER") != "1":
        threading.Timer(1.0, open_browser, args=(url,)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出。")
    finally:
        server.server_close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print(f"启动失败：{exc}", file=sys.stderr)
        input("按回车键退出…")
        sys.exit(1)
