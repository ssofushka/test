#!/usr/bin/env python3
"""Start a safe localhost-only Office Class demonstration teacher account."""
from __future__ import annotations

import os
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ["OFFICE_DEMO_MODE"] = "1"
os.environ["OFFICE_HOST"] = "127.0.0.1"
os.environ["OFFICE_SECURE_COOKIES"] = "0"  # HTTP only on local loopback.
os.environ["OFFICE_ADMIN_USERNAME"] = "teacher-demo"
os.environ["OFFICE_ADMIN_PASSWORD"] = "DemoTeacher2026!"
os.environ["OFFICE_DATA_DIR"] = str(HERE.parent / ".office-class-demo-private")

import server


def main():
    # Original PowerPoint export is a one-time local operation, not a reconstruction.
    if os.environ.get("OFFICE_SKIP_POWERPOINT_EXPORT") != "1":
        try:
            from scripts.export_powerpoint_slides import render_all
            render_all()
        except Exception as error:
            print("Презентации пока нельзя показать точно: " + str(error), flush=True)
            print("PPTX доступны без изменений; для полного просмотра нужен PowerPoint.", flush=True)
    try:
        site = server.create_server("127.0.0.1", 8000)
    except OSError:
        site = server.create_server("127.0.0.1", 0)
    url = f"http://127.0.0.1:{site.server_port}/login.html"
    print("=" * 60, flush=True)
    print("Office Class — ТОЛЬКО ЛОКАЛЬНЫЙ ТЕСТОВЫЙ РЕЖИМ", flush=True)
    print("Адрес входа:", url, flush=True)
    print("Логин: teacher-demo", flush=True)
    print("Пароль: DemoTeacher2026!", flush=True)
    print("Для остановки нажмите Ctrl+C.", flush=True)
    print("Никогда не разворачивайте этот тестовый аккаунт в интернете.", flush=True)
    print("=" * 60, flush=True)
    try:
        webbrowser.open(url)
        site.serve_forever()
    except KeyboardInterrupt:
        print("\nСервер остановлен.")
    finally:
        site.server_close()


if __name__ == "__main__":
    main()
