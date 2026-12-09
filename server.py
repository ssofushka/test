#!/usr/bin/env python3
"""Office Class: course website with private student submissions.

Standard-library-only Python 3.10+ backend. The existing website remains
static and usable without this server; submitting work requires the server.
Deploy behind HTTPS; configure OFFICE_TEACHER_TOKEN before accepting work.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit, unquote

ROOT = Path(__file__).resolve().parent
STORAGE = Path(os.environ.get("OFFICE_DATA_DIR", str(ROOT.parent / ".office-class-private"))).expanduser().resolve()
UPLOADS = STORAGE / "uploads"
DATABASE = STORAGE / "submissions.sqlite3"
TEACHER_TOKEN = os.environ.get("OFFICE_TEACHER_TOKEN", "").strip()
FILE_LIMIT = 20 * 1024 * 1024
ALLOWED = {".ods", ".xlsx", ".xls", ".pdf", ".zip"}
INTERNAL = ("/.git/", "/.github/", "/scripts/", "/tests/", "/private/")
MAX_NAME = 100
MAX_GROUP = 35


def init_storage():
    UPLOADS.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DATABASE) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS submissions(
            id TEXT PRIMARY KEY,
            lesson INTEGER NOT NULL,
            student TEXT NOT NULL,
            group_name TEXT NOT NULL,
            filename TEXT NOT NULL,
            stored TEXT NOT NULL,
            size INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_sub_date ON submissions(created_at)")
        db.commit()


def clean(value, limit):
    value = re.sub(r"[\x00-\x1f\x7f]", " ", str(value or "")).strip()
    return value[:limit]


def check_file(filename, data):
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED:
        raise ValueError("Разрешены только ODS, XLSX, XLS, PDF и ZIP.")
    if not data:
        raise ValueError("Выбран пустой файл.")
    if len(data) > FILE_LIMIT:
        raise ValueError("Файл больше 20 МБ.")
    if suffix in (".ods", ".xlsx", ".zip") and not data.startswith(b"PK\x03\x04"):
        raise ValueError("Повреждённый или неверно названный архив/таблица.")
    if suffix == ".pdf" and not data.startswith(b"%PDF-"):
        raise ValueError("Файл не является PDF.")
    if suffix == ".xls" and not data.startswith(b"\xd0\xcf\x11\xe0"):
        raise ValueError("Файл не является XLS.")


def parse_form(handler):
    value = handler.headers.get("Content-Length", "")
    if not value.isdigit():
        raise ValueError("Не указан размер отправляемых данных.")
    length = int(value)
    if not 0 < length < FILE_LIMIT + 1024 * 1024:
        raise ValueError("Размер запроса слишком велик (максимум 20 МБ).")
    content_type = handler.headers.get("Content-Type", "")
    if not content_type.lower().startswith("multipart/form-data;"):
        raise ValueError("Ожидается форма с прикреплённым файлом.")
    body = handler.rfile.read(length)
    message = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("utf-8") +
        b"\r\nMIME-Version: 1.0\r\n\r\n" + body
    )
    if not message.is_multipart():
        raise ValueError("Невозможно прочитать форму.")
    fields, uploaded = {}, None
    for part in message.iter_parts():
        if part.get_content_disposition() != "form-data":
            continue
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        raw = part.get_payload(decode=True) or b""
        if name == "file" and filename is not None:
            filename = clean(Path(filename.replace("\\", "/")).name, 180)
            uploaded = (filename, raw)
        elif name:
            fields[str(name)] = raw.decode("utf-8", "replace")
    if uploaded is None:
        raise ValueError("Выберите файл работы.")
    return fields, uploaded


class Handler(SimpleHTTPRequestHandler):
    server_version = "OfficeClass/2.0"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        super().end_headers()

    def send_json(self, status, value):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def is_teacher(self):
        header = self.headers.get("Authorization", "")
        return bool(
            TEACHER_TOKEN and header.startswith("Bearer ") and
            secrets.compare_digest(header[7:], TEACHER_TOKEN)
        )

    def require_teacher(self):
        if not TEACHER_TOKEN:
            self.send_json(503, {"error": "Серверу не задан ключ преподавателя."})
            return False
        if not self.is_teacher():
            self.send_json(401, {"error": "Неверный ключ преподавателя."})
            return False
        return True

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path == "/api/health":
            return self.send_json(200, {
                "ok": bool(TEACHER_TOKEN),
                "uploads": bool(TEACHER_TOKEN),
                "max_file_mb": 20,
            })
        if path == "/api/submissions":
            if not self.require_teacher():
                return
            with sqlite3.connect(DATABASE) as db:
                db.row_factory = sqlite3.Row
                result = db.execute(
                    "SELECT id,lesson,student,group_name,filename,size,created_at "
                    "FROM submissions ORDER BY created_at DESC LIMIT 1000"
                ).fetchall()
            return self.send_json(200, [dict(item) for item in result])
        match = re.fullmatch(r"/api/submissions/([a-f0-9-]{36})/file", path)
        if match:
            if not self.require_teacher():
                return
            with sqlite3.connect(DATABASE) as db:
                row = db.execute(
                    "SELECT filename,stored FROM submissions WHERE id=?",
                    (match.group(1),)
                ).fetchone()
            if row is None:
                return self.send_json(404, {"error": "Работа не найдена."})
            filename, stored = row
            file = (UPLOADS / stored).resolve()
            if not file.is_relative_to(UPLOADS.resolve()) or not file.is_file():
                return self.send_json(404, {"error": "Файл недоступен."})
            content = file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header(
                "Content-Disposition",
                "attachment; filename*=UTF-8''" + quote(filename, safe="")
            )
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return
        if path.startswith("/api/"):
            return self.send_json(404, {"error": "Адрес API не существует."})
        # The source code and archives are not part of the student's web UI.
        if (path in ("/server.py", "/teacher.py", "/.env", "/assets/lab-original.zip")
                or any(path.startswith(prefix) for prefix in INTERNAL)
                or path.startswith("/.office-class-private/")):
            return self.send_json(404, {"error": "Не найдено."})
        return super().do_GET()

    def do_POST(self):
        path = unquote(urlsplit(self.path).path)
        if path != "/api/submissions":
            return self.send_json(404, {"error": "Неизвестный адрес."})
        if not TEACHER_TOKEN:
            return self.send_json(503, {"error": "Отправка работ ещё не настроена."})
        with self.server.attempt_lock:
            now = time.time()
            address = self.client_address[0]
            bucket = self.server.attempts.setdefault(address, [])
            bucket[:] = [t for t in bucket if now - t < 60]
            if len(bucket) >= 8:
                return self.send_json(429, {"error": "Слишком много попыток. Попробуйте позже."})
            bucket.append(now)
        try:
            fields, (filename, content) = parse_form(self)
            lesson = int(fields.get("lesson_id", 0))
            if lesson not in range(1, 14):
                raise ValueError("Неизвестная тема.")
            student = clean(fields.get("student"), MAX_NAME)
            group = clean(fields.get("group_name"), MAX_GROUP)
            if len(student) < 2:
                raise ValueError("Укажи фамилию и имя или идентификатор ученика.")
            check_file(filename, content)
            key = str(uuid.uuid4())
            suffix = Path(filename).suffix.lower()
            stored = key + suffix
            with (UPLOADS / stored).open("xb") as file:
                file.write(content)
            timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            try:
                with sqlite3.connect(DATABASE) as db:
                    db.execute(
                        "INSERT INTO submissions VALUES(?,?,?,?,?,?,?,?)",
                        (key, lesson, student, group, filename, stored, len(content), timestamp)
                    )
                    db.commit()
            except Exception:
                (UPLOADS / stored).unlink(missing_ok=True)
                raise
            return self.send_json(201, {
                "id": key, "filename": filename, "received_at": timestamp
            })
        except (ValueError, TypeError) as error:
            return self.send_json(400, {"error": str(error)})
        except Exception:
            return self.send_json(500, {"error": "Ошибка сохранения работы."})


def create_server(host="127.0.0.1", port=8000):
    init_storage()
    server = ThreadingHTTPServer((host, port), Handler)
    server.attempt_lock = threading.Lock()
    server.attempts = {}
    return server


def main():
    host = os.environ.get("OFFICE_HOST", "127.0.0.1")
    port = int(os.environ.get("OFFICE_PORT", "8000"))
    server = create_server(host, port)
    print(f"Office Class: http://{host}:{server.server_port}")
    if not TEACHER_TOKEN:
        print("OFFICE_TEACHER_TOKEN не задан: отправка работ отключена.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nСервер остановлен.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
