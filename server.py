#!/usr/bin/env python3
"""Office Class: static website + a small local submission/material server.

Python 3.10+; no external dependencies. For classroom/public deployment,
place behind HTTPS and a proper authentication/reverse-proxy service.
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
import time
import uuid
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
PRIVATE = ROOT / "private"
UPLOADS = PRIVATE / "submissions"
MEDIA_ROOT = PUBLIC / "media"
DATABASE = PRIVATE / "office.sqlite3"
MEDIA_INDEX = PRIVATE / "media.json"
MAX_STUDENT_FILE = 20 * 1024 * 1024
MAX_MEDIA_FILE = 150 * 1024 * 1024
STUDENT_EXTENSIONS = {".ods", ".xlsx", ".xls", ".pdf", ".zip"}
MEDIA_EXTENSIONS = {
    "slides": {".pdf", ".pptx"},
    "video": {".mp4"},
    "assignment": {".pdf"},
    "template": {".ods", ".xlsx"},
    "example": {".ods", ".xlsx"},
    "topics": {".pdf"},
}
KNOWN_PAGES = {1: 32, 2: 19, 3: 19, 4: 17, 5: 9, 6: 18, 7: 17, 8: 18, 9: 18, 10: 19, 11: 21, 12: 20, 13: 16}
TEACHER_TOKEN = os.environ.get("OFFICE_TEACHER_TOKEN", "").strip()


def init_storage():
    PRIVATE.mkdir(exist_ok=True, parents=True)
    UPLOADS.mkdir(exist_ok=True, parents=True)
    MEDIA_ROOT.mkdir(exist_ok=True, parents=True)
    with sqlite3.connect(DATABASE) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS submissions(
            id TEXT PRIMARY KEY,
            lesson_id INTEGER NOT NULL,
            student TEXT NOT NULL,
            group_name TEXT NOT NULL DEFAULT '',
            filename TEXT NOT NULL,
            stored TEXT NOT NULL,
            size INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_submissions_date ON submissions(created_at)")
        db.commit()
    if not MEDIA_INDEX.exists():
        MEDIA_INDEX.write_text("{}\n", encoding="utf-8")


def load_media():
    try:
        index = json.loads(MEDIA_INDEX.read_text(encoding="utf-8"))
        if not isinstance(index, dict):
            index = {}
    except (OSError, ValueError):
        index = {}
    # Pre-rendered course videos bundled with the web application.
    # An uploaded replacement in the teacher panel takes precedence.
    for lesson_number in range(1, 14):
        item = MEDIA_ROOT / f"{lesson_number:02d}" / "video.mp4"
        if item.is_file():
            index.setdefault(str(lesson_number), {}).setdefault("video", {
                "url": f"/media/{lesson_number:02d}/video.mp4",
                "filename": f"Видеоурок {lesson_number}.mp4"
            })
    return index


def save_media(value):
    temp = MEDIA_INDEX.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(MEDIA_INDEX)


def clean_human(value, max_length):
    value = re.sub(r"[\x00-\x1f\x7f]", " ", str(value or "")).strip()
    return value[:max_length]


class Handler(SimpleHTTPRequestHandler):
    server_version = "OfficeClass/1.0"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC), **kwargs)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        super().end_headers()

    def reply(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        from secrets import compare_digest
        supplied = self.headers.get("Authorization", "")
        return bool(TEACHER_TOKEN and supplied.startswith("Bearer ") and
                    compare_digest(supplied[7:], TEACHER_TOKEN))

    def teacher_only(self):
        if not TEACHER_TOKEN:
            self.reply(503, {"error": "Ключ преподавателя не задан на сервере."})
            return False
        if not self.authorized():
            self.reply(401, {"error": "Неверный ключ преподавателя."})
            return False
        return True

    def parse_form(self, limit):
        raw_length = self.headers.get("Content-Length", "")
        if not raw_length.isdigit():
            raise ValueError("Не указан размер запроса.")
        length = int(raw_length)
        if length < 1 or length > limit + 1024 * 1024:
            raise ValueError("Размер файла превышает допустимый.")
        content_type = self.headers.get("Content-Type", "")
        if not content_type.startswith("multipart/form-data;"):
            raise ValueError("Ожидается форма с прикреплённым файлом.")
        body = self.rfile.read(length)
        envelope = ("Content-Type: " + content_type + "\r\nMIME-Version: 1.0\r\n\r\n").encode() + body
        message = BytesParser(policy=policy.default).parsebytes(envelope)
        if not message.is_multipart():
            raise ValueError("Невозможно прочитать форму.")
        fields, upload = {}, None
        for part in message.iter_parts():
            if part.get_content_disposition() != "form-data":
                continue
            name = part.get_param("name", header="content-disposition")
            filename = part.get_filename()
            content = part.get_payload(decode=True)
            if filename is not None and name == "file":
                safe_name = Path(filename.replace("\\", "/")).name
                safe_name = clean_human(safe_name, 180)
                upload = (safe_name, content or b"")
            elif name:
                fields[str(name)] = (content or b"").decode("utf-8", "replace")
        if upload is None:
            raise ValueError("Файл не выбран.")
        if len(upload[1]) > limit:
            raise ValueError("Файл превышает лимит.")
        return fields, upload

    @staticmethod
    def lesson_id(value):
        try:
            number = int(value)
            if number in range(1, 14):
                return number
        except (ValueError, TypeError):
            pass
        raise ValueError("Неизвестная тема.")

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path == "/api/health":
            return self.reply(200, {"ok": True})
        if path == "/api/media":
            return self.reply(200, load_media())
        if path == "/api/submissions":
            if not self.teacher_only():
                return
            with sqlite3.connect(DATABASE) as db:
                db.row_factory = sqlite3.Row
                rows = db.execute("""SELECT id, lesson_id, student, group_name,
                       filename, size, created_at FROM submissions
                       ORDER BY created_at DESC LIMIT 1000""").fetchall()
            return self.reply(200, [dict(x) for x in rows])
        match = re.fullmatch(r"/api/submissions/([a-f0-9-]{36})/file", path)
        if match:
            if not self.teacher_only():
                return
            with sqlite3.connect(DATABASE) as db:
                db.row_factory = sqlite3.Row
                item = db.execute("SELECT filename,stored FROM submissions WHERE id=?", (match.group(1),)).fetchone()
            if item is None:
                return self.reply(404, {"error": "Работа не найдена."})
            stored = (UPLOADS / item["stored"]).resolve()
            if not stored.is_relative_to(UPLOADS.resolve()) or not stored.is_file():
                return self.reply(404, {"error": "Файл недоступен."})
            data = stored.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", "attachment")
            self.send_header("X-Download-Name", item["filename"].encode("ascii", "ignore").decode("ascii") or "work.ods")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if path.startswith("/api/"):
            return self.reply(404, {"error": "Адрес API не существует."})
        return super().do_GET()

    def do_POST(self):
        path = unquote(urlsplit(self.path).path)
        if path == "/api/submissions":
            try:
                # Small in-memory limit per source IP for this teaching demo.
                now = time.time()
                peer = self.client_address[0]
                events = self.server.attempts.setdefault(peer, [])
                events[:] = [t for t in events if now - t < 60]
                if len(events) >= 8:
                    return self.reply(429, {"error": "Слишком много попыток. Попробуйте позже."})
                events.append(now)
                fields, (filename, payload) = self.parse_form(MAX_STUDENT_FILE)
                lid = self.lesson_id(fields.get("lesson_id"))
                student = clean_human(fields.get("student"), 100)
                group = clean_human(fields.get("group_name"), 70)
                suffix = Path(filename).suffix.lower()
                if not student:
                    raise ValueError("Укажите имя или идентификатор учащегося.")
                if suffix not in STUDENT_EXTENSIONS:
                    raise ValueError("Разрешены только ODS, XLSX, XLS, PDF и ZIP.")
                if not payload:
                    raise ValueError("Пустой файл.")
                sid = str(uuid.uuid4())
                stored = sid + suffix
                with (UPLOADS / stored).open("xb") as target:
                    target.write(payload)
                timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
                try:
                    with sqlite3.connect(DATABASE) as db:
                        db.execute("""INSERT INTO submissions
                        (id,lesson_id,student,group_name,filename,stored,size,created_at)
                        VALUES (?,?,?,?,?,?,?,?)""",
                        (sid, lid, student, group, filename, stored, len(payload), timestamp))
                        db.commit()
                except Exception:
                    (UPLOADS / stored).unlink(missing_ok=True)
                    raise
                return self.reply(201, {"id": sid, "filename": filename, "received_at": timestamp})
            except ValueError as ex:
                return self.reply(400, {"error": str(ex)})
            except Exception:
                return self.reply(500, {"error": "Ошибка сохранения работы."})
        if path == "/api/materials":
            if not self.teacher_only():
                return
            try:
                fields, (filename, payload) = self.parse_form(MAX_MEDIA_FILE)
                lid = self.lesson_id(fields.get("lesson_id"))
                kind = str(fields.get("kind") or "").strip()
                suffix = Path(filename).suffix.lower()
                if kind not in MEDIA_EXTENSIONS or suffix not in MEDIA_EXTENSIONS[kind]:
                    raise ValueError("Неверный формат материала для выбранного раздела.")
                if not payload:
                    raise ValueError("Пустой файл.")
                # PDF pages are optional; unknown count remains open-ended in viewer.
                pages = None
                if fields.get("pages", "").strip():
                    pages = int(fields["pages"])
                    if not 1 <= pages <= 200:
                        raise ValueError("Укажите от 1 до 200 слайдов.")
                folder = MEDIA_ROOT / f"{lid:02d}"
                folder.mkdir(parents=True, exist_ok=True)
                if kind == "slides" and suffix == ".pptx":
                    # Preserve the presentation layout; publish a PDF rendering for
                    # browser paging and a sanitized PPTX for optional download.
                    office = shutil.which("libreoffice") or shutil.which("soffice")
                    if not office:
                        for candidate in ("/Applications/LibreOffice.app/Contents/MacOS/soffice",
                                          "C:\\Program Files\\LibreOffice\\program\\soffice.exe"):
                            if Path(candidate).is_file():
                                office = candidate
                                break
                    if not office:
                        raise ValueError("Для публикации PPTX установите LibreOffice или загрузите подготовленный PDF.")
                    with tempfile.TemporaryDirectory(prefix="office-class-") as workdir:
                        work = Path(workdir)
                        incoming = work / "incoming.pptx"
                        clean = work / "slides.pptx"
                        incoming.write_bytes(payload)
                        from scripts.prepare_materials import rewrite_office
                        rewrite_office(incoming, clean, "pptx")
                        result = subprocess.run(
                            [office, "-env:UserInstallation=" + (work / "lo-profile").as_uri(),
                             "--headless", "--convert-to", "pdf",
                             "--outdir", str(work), str(clean)],
                            capture_output=True, timeout=120, check=False,
                        )
                        pdf = work / "slides.pdf"
                        if result.returncode or not pdf.is_file():
                            raise ValueError("Не удалось преобразовать презентацию в PDF. Проверьте PPTX в LibreOffice.")
                        pdf_target = folder / "slides.pdf"
                        pptx_target = folder / "presentation.pptx"
                        shutil.copyfile(pdf, pdf_target)
                        shutil.copyfile(clean, pptx_target)
                        with zipfile.ZipFile(clean) as archive:
                            count = sum(bool(re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", name))
                                        for name in archive.namelist())
                    entry = {
                        "url": f"/media/{lid:02d}/slides.pdf",
                        "original_url": f"/media/{lid:02d}/presentation.pptx",
                        "filename": filename,
                        "pages": pages or count or KNOWN_PAGES.get(lid),
                    }
                else:
                    name = kind + suffix
                    stored = folder / name
                    temp = folder / (name + ".upload")
                    temp.write_bytes(payload)
                    temp.replace(stored)
                    entry = {"url": f"/media/{lid:02d}/{name}", "filename": filename}
                    if kind == "slides":
                        entry["pages"] = pages or KNOWN_PAGES.get(lid)
                index = load_media()
                index.setdefault(str(lid), {})[kind] = entry
                save_media(index)
                return self.reply(201, {"filename": filename, "url": entry["url"]})
            except (ValueError, TypeError) as ex:
                return self.reply(400, {"error": str(ex)})
            except Exception:
                return self.reply(500, {"error": "Ошибка публикации материала."})
        return self.reply(404, {"error": "Неизвестный адрес."})

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.address_string(), fmt % args))


def main():
    init_storage()
    host = os.environ.get("OFFICE_HOST", "127.0.0.1")
    port = int(os.environ.get("OFFICE_PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Handler)
    server.attempts = {}
    print(f"Office Class: http://{host}:{port}")
    if not TEACHER_TOKEN:
        print("Внимание: OFFICE_TEACHER_TOKEN не задан. Кабинет преподавателя закрыт.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nСервер остановлен.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
