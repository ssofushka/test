#!/usr/bin/env python3
"""Office Class: course website and account-based student submissions.

Python 3.10+ standard library only. Deploy behind HTTPS and a hardened
reverse proxy for use over the internet; never expose this simple HTTP
server directly on a public interface without a trusted proxy.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import posixpath
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
import uuid
import zipfile
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from http import cookies
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit, unquote, parse_qs

from course_exercises import public_tasks, grade, task_set

ROOT = Path(__file__).resolve().parent
DEMO_MODE = os.environ.get("OFFICE_DEMO_MODE", "0") == "1"
DEMO_LOGIN = "teacher-demo"
DEMO_PASSWORD = "DemoTeacher2026!"
DATA_DEFAULT = ".office-class-demo-private" if DEMO_MODE else ".office-class-private"
STORAGE = Path(os.environ.get("OFFICE_DATA_DIR", str(ROOT.parent / DATA_DEFAULT))).expanduser().resolve()
UPLOADS = STORAGE / "uploads"
DATABASE = STORAGE / "submissions.sqlite3"
MAX_UPLOAD = 20 * 1024 * 1024
ALLOWED = {".ods", ".xlsx", ".xls", ".pdf", ".zip"}
PASSWORD_ITERATIONS = 260000
SESSION_LIFETIME = 12 * 3600
COOKIE_NAME = "office_class_session"
SECURE_COOKIES = os.environ.get("OFFICE_SECURE_COOKIES", "0") == "1"
ADMIN_USERNAME = os.environ.get("OFFICE_ADMIN_USERNAME", DEMO_LOGIN if DEMO_MODE else "").strip()
ADMIN_PASSWORD = os.environ.get("OFFICE_ADMIN_PASSWORD", DEMO_PASSWORD if DEMO_MODE else "")
INTERNAL_PREFIXES = ("/.git/", "/.github/", "/scripts/", "/tests/", "/private/")
INTERNAL_FILES = {"/server.py", "/course_exercises.py", "/.env", "/assets/lab-original.zip"}

def now_utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def clean(value, size):
    return re.sub(r"[\x00-\x1f\x7f]", " ", str(value or "")).strip()[:size]

def normalize_username(value):
    name = unicodedata.normalize("NFC", str(value or "")).casefold().strip()
    if not re.fullmatch(r"[\w.-]{3,40}", name, re.UNICODE):
        raise ValueError("Логин: от 3 до 40 букв, цифр, точек, дефисов или подчёркиваний.")
    return name

def password_hash(password):
    if not isinstance(password, str) or len(password) < 10:
        raise ValueError("Пароль должен содержать не менее 10 символов.")
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)
    return "pbkdf2_sha256$%d$%s$%s" % (
        PASSWORD_ITERATIONS, base64.urlsafe_b64encode(salt).decode(),
        base64.urlsafe_b64encode(digest).decode()
    )

def verify_password(password, encoded):
    try:
        algorithm, rounds, b64salt, b64digest = encoded.split("$")
        if algorithm != "pbkdf2_sha256" or not 1 <= int(rounds) <= 1_000_000:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", str(password).encode("utf-8"),
            base64.urlsafe_b64decode(b64salt), int(rounds)
        )
        return hmac.compare_digest(digest, base64.urlsafe_b64decode(b64digest))
    except (ValueError, TypeError, KeyError, UnicodeError):
        return False

def init_storage():
    UPLOADS.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DATABASE) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS users(
            id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL, group_name TEXT NOT NULL DEFAULT '',
            role TEXT NOT NULL CHECK(role IN ('teacher','student')),
            password_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
            must_change_password INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS sessions(
            token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL,
            csrf TEXT NOT NULL, expires_at INTEGER NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS submissions(
            id TEXT PRIMARY KEY, lesson INTEGER NOT NULL, student TEXT NOT NULL,
            group_name TEXT NOT NULL, filename TEXT NOT NULL,
            stored TEXT NOT NULL, size INTEGER NOT NULL,
            created_at TEXT NOT NULL, user_id TEXT
        )""")
        columns = {row[1] for row in db.execute("PRAGMA table_info(submissions)")}
        migrations = {
            "user_id": "TEXT",
            "status": "TEXT NOT NULL DEFAULT 'submitted'",
            "feedback": "TEXT NOT NULL DEFAULT ''",
            "reviewed_at": "TEXT",
            "reviewed_by": "TEXT",
            "revision_of": "TEXT",
        }
        for col, definition in migrations.items():
            if col not in columns:
                db.execute(f"ALTER TABLE submissions ADD COLUMN {col} {definition}")
        db.execute("""CREATE TABLE IF NOT EXISTS lesson_visits(
            user_id TEXT NOT NULL, lesson INTEGER NOT NULL,
            last_viewed TEXT NOT NULL, PRIMARY KEY(user_id, lesson)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS exercise_attempts(
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL,
            lesson INTEGER NOT NULL, score INTEGER NOT NULL,
            total INTEGER NOT NULL, percent INTEGER NOT NULL,
            answers_json TEXT NOT NULL, created_at TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS mission_results(
            user_id TEXT NOT NULL, lesson INTEGER NOT NULL,
            mission_id TEXT NOT NULL, answer_json TEXT NOT NULL,
            correct INTEGER NOT NULL, checked_at TEXT NOT NULL,
            PRIMARY KEY (user_id,lesson,mission_id)
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_mission_user ON mission_results(user_id,lesson)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_exercise_user ON exercise_attempts(user_id, lesson)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_visits_user ON lesson_visits(user_id)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_sub_date ON submissions(created_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_sub_user ON submissions(user_id)")
        count = db.execute("SELECT COUNT(*) FROM users WHERE role='teacher'").fetchone()[0]
        if count == 0:
            if not (ADMIN_USERNAME and len(ADMIN_PASSWORD) >= 12):
                raise RuntimeError(
                    "Для первоначального запуска задайте OFFICE_ADMIN_USERNAME "
                    "и OFFICE_ADMIN_PASSWORD (не менее 12 символов). "
                    "Открытой регистрации преподавателей нет."
                )
            username = normalize_username(ADMIN_USERNAME)
            db.execute(
                "INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?)",
                (str(uuid.uuid4()), username, "Преподаватель", "", "teacher",
                 password_hash(ADMIN_PASSWORD), 1, 0, now_utc())
            )
        db.commit()

def public_user(row):
    return {
        "id": row["id"], "username": row["username"],
        "display_name": row["display_name"], "group_name": row["group_name"],
        "role": row["role"], "active": bool(row["active"]),
        "must_change_password": bool(row["must_change_password"])
    }

def load_progress(db, user_id):
    """Single consolidated view of a student's durable lesson and grading data."""
    visited = {
        row["lesson"]: row["last_viewed"]
        for row in db.execute(
            "SELECT lesson,last_viewed FROM lesson_visits WHERE user_id=?", (user_id,)
        )
    }
    attempt_rows = db.execute(
        """SELECT lesson,COUNT(*) AS attempts,MAX(percent) AS best_percent
           FROM exercise_attempts WHERE user_id=? GROUP BY lesson""", (user_id,)
    ).fetchall()
    attempts = {row["lesson"]: dict(row) for row in attempt_rows}
    latest_attempt = {}
    for row in db.execute(
        """SELECT lesson,score,total,percent,created_at
           FROM exercise_attempts WHERE user_id=?
           ORDER BY created_at DESC,rowid DESC""", (user_id,)
    ):
        latest_attempt.setdefault(row["lesson"], dict(row))
    # Current interactive checks are one-shot and persisted separately from legacy quizzes.
    mission_scores = {}
    for row in db.execute(
        """SELECT lesson,COUNT(*) AS checked,SUM(correct) AS correct
           FROM mission_results WHERE user_id=? GROUP BY lesson""", (user_id,)
    ):
        mission_scores[row["lesson"]] = {
            "checked": row["checked"], "correct": row["correct"]
        }
    most_recent = {}
    submission_counts = {}
    for row in db.execute(
        """SELECT id,lesson,status,feedback,filename,created_at,
                  reviewed_at,revision_of
           FROM submissions WHERE user_id=?
           ORDER BY created_at DESC,rowid DESC""", (user_id,)
    ):
        lesson = row["lesson"]
        submission_counts[lesson] = submission_counts.get(lesson, 0) + 1
        most_recent.setdefault(lesson, dict(row))
    lessons = []
    for lesson in range(1, 14):
        last = most_recent.get(lesson, {})
        score = latest_attempt.get(lesson, {})
        stats = attempts.get(lesson, {})
        checked = mission_scores.get(lesson, {}).get("checked", 0)
        right = mission_scores.get(lesson, {}).get("correct", 0)
        expected = len(task_set(lesson))
        instant_percent = round(100 * right / expected) if checked else None
        lessons.append({
            "lesson": lesson, "visited": lesson in visited,
            "missions_checked": checked,
            "missions_correct": right,
            "missions_total": expected,
            "missions_finished": checked == expected,
            "last_viewed": visited.get(lesson),
            "attempts": checked or stats.get("attempts", 0),
            "best_percent": instant_percent if checked else stats.get("best_percent"),
            "last_percent": instant_percent if checked else score.get("percent"),
            "last_score": right if checked else score.get("score"),
            "exercise_total": expected if checked else score.get("total"),
            "last_trained": score.get("created_at"),
            "submission_count": submission_counts.get(lesson, 0),
            "submission_status": last.get("status"),
            "submission_feedback": last.get("feedback", ""),
            "submission_file": last.get("filename"),
            "submission_id": last.get("id"),
            "submission_at": last.get("created_at"),
            "reviewed_at": last.get("reviewed_at"),
        })
    result = {
        "viewed": sum(x["visited"] for x in lessons),
        "trained": sum(x["missions_finished"] or x["attempts"] > 0 for x in lessons),
        "accepted": sum(x["submission_status"] == "accepted" for x in lessons),
        "awaiting_review": sum(x["submission_status"] == "submitted" for x in lessons),
        "needs_revision": sum(x["submission_status"] == "revision" for x in lessons),
        "completed": sum(x["submission_status"] == "accepted" for x in lessons),
        "total_lessons": 13,
    }
    return {"lessons": lessons, "summary": result}


def check_upload(filename, content):
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED:
        raise ValueError("Разрешены только ODS, XLSX, XLS, PDF и ZIP.")
    if not content or len(content) > MAX_UPLOAD:
        raise ValueError("Файл пустой или больше 20 МБ.")
    if ext in {".ods", ".xlsx", ".zip"} and (
        not content.startswith(b"PK\x03\x04") or not zipfile.is_zipfile(io.BytesIO(content))
    ):
        raise ValueError("Файл таблицы/архив повреждён или имеет неверный формат.")
    if ext == ".pdf" and not content.startswith(b"%PDF-"):
        raise ValueError("Файл не является PDF.")
    if ext == ".xls" and not content.startswith(b"\xd0\xcf\x11\xe0"):
        raise ValueError("Файл не является XLS.")

def parse_multipart(handler):
    length = handler.headers.get("Content-Length", "")
    if not length.isdigit() or not 0 < int(length) <= MAX_UPLOAD + 1024 * 1024:
        raise ValueError("Недопустимый размер запроса (максимум 20 МБ).")
    content_type = handler.headers.get("Content-Type", "")
    if not content_type.lower().startswith("multipart/form-data;"):
        raise ValueError("Ожидается прикреплённый файл.")
    message = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("utf-8")
        + b"\r\nMIME-Version: 1.0\r\n\r\n"
        + handler.rfile.read(int(length))
    )
    if not message.is_multipart():
        raise ValueError("Не удалось прочитать прикреплённый файл.")
    fields, attachment = {}, None
    for part in message.iter_parts():
        if part.get_content_disposition() != "form-data":
            continue
        name = part.get_param("name", header="content-disposition")
        raw = part.get_payload(decode=True) or b""
        if name == "file" and part.get_filename() is not None:
            filename = clean(Path(part.get_filename().replace("\\", "/")).name, 180)
            attachment = (filename, raw)
        elif name:
            fields[str(name)] = raw.decode("utf-8", "replace")
    if attachment is None:
        raise ValueError("Файл не выбран.")
    return fields, attachment

def make_temp_password():
    return secrets.token_urlsafe(15)

class Handler(SimpleHTTPRequestHandler):
    server_version = "OfficeClass/3.0"
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        pathname = unquote(urlsplit(self.path).path)
        if re.fullmatch(r"/slides/[0-9]{2}/[0-9]{3}\.webp", pathname):
            self.send_header("Cache-Control", "public, max-age=3600")
        else:
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def respond(self, status, value, cookie=None):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def set_cookie(self, value, max_age):
        raw = "%s=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d" % (
            COOKIE_NAME, value, max_age
        )
        if SECURE_COOKIES:
            raw += "; Secure"
        return raw

    def db_connect(self):
        db = sqlite3.connect(DATABASE, timeout=15)
        db.row_factory = sqlite3.Row
        return db

    def actor(self):
        jar = cookies.SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie", ""))
        except cookies.CookieError:
            return None
        if COOKIE_NAME not in jar:
            return None
        raw_token = jar[COOKIE_NAME].value
        if len(raw_token) < 24 or len(raw_token) > 160:
            return None
        with self.db_connect() as db:
            row = db.execute(
                """SELECT u.*, s.csrf, s.token_hash
                   FROM sessions s JOIN users u ON u.id=s.user_id
                   WHERE s.token_hash=? AND s.expires_at>? AND u.active=1""",
                (hashlib.sha256(raw_token.encode()).hexdigest(), int(time.time()))
            ).fetchone()
        return row

    def require(self, role=None):
        row = self.actor()
        if row is None:
            self.respond(401, {"error": "Войди в свой аккаунт."})
            return None
        if role and row["role"] != role:
            self.respond(403, {"error": "Недостаточно прав."})
            return None
        return row

    def csrf_ok(self, actor):
        supplied = self.headers.get("X-CSRF-Token", "")
        if not supplied or not hmac.compare_digest(supplied, actor["csrf"]):
            self.respond(403, {"error": "Недействительный защитный код. Перезагрузи страницу."})
            return False
        return True

    def same_origin(self):
        origin = self.headers.get("Origin")
        if origin:
            expected = "%s://%s" % (
                "https" if SECURE_COOKIES else "http",
                self.headers.get("Host", "")
            )
            if origin != expected:
                self.respond(403, {"error": "Недопустимый источник запроса."})
                return False
        return True

    def json_body(self):
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or not 0 < int(length) <= 65536:
            raise ValueError("Неверный размер запроса.")
        if "application/json" not in self.headers.get("Content-Type", ""):
            raise ValueError("Ожидается JSON.")
        data = json.loads(self.rfile.read(int(length)))
        if not isinstance(data, dict):
            raise ValueError("Ожидается объект JSON.")
        return data

    def rate_limit(self, scope, limit=8):
        now = time.time()
        key = (scope, self.client_address[0])
        with self.server.attempt_lock:
            attempts = self.server.attempts.setdefault(key, [])
            attempts[:] = [x for x in attempts if now - x < 60]
            if len(attempts) >= limit:
                self.respond(429, {"error": "Слишком много попыток. Попробуй позже."})
                return False
            attempts.append(now)
        return True

    def send_private_resource(self, file, filename):
        if not file.is_file():
            return self.respond(404, {"error": "Материал не найден."})
        contents = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.oasis.opendocument.spreadsheet")
        self.send_header("Content-Disposition",
                         "attachment; filename*=UTF-8''" + quote(filename, safe=""))
        self.send_header("Content-Length", str(len(contents)))
        self.send_header("Cache-Control", "private, no-store")
        self.end_headers()
        self.wfile.write(contents)

    def safe_path(self):
        return posixpath.normpath("/" + unquote(urlsplit(self.path).path).lstrip("/"))

    def is_blocked_static(self, path):
        return (path in INTERNAL_FILES
                or path == "/examples" or path.startswith("/examples/")
                or path == "/teacher" or path.startswith("/teacher/")
                or any(path == prefix.rstrip("/") or path.startswith(prefix)
                       for prefix in INTERNAL_PREFIXES)
                or path.startswith("/.office-class-private/"))

    def do_HEAD(self):
        if self.is_blocked_static(self.safe_path()):
            return self.send_error(404)
        return super().do_HEAD()

    def do_GET(self):
        path = self.safe_path()
        if path == "/api/health":
            return self.respond(200, {"ok": True, "accounts": True, "uploads": True, "demo": DEMO_MODE})
        if path == "/api/auth/me":
            actor = self.require()
            if actor is None: return
            return self.respond(200, {"user": public_user(actor), "csrf_token": actor["csrf"]})
        example = re.fullmatch(r"/api/examples/(0[1-9]|1[0-2]|05-v[12])\.ods", path)
        if example:
            teacher = self.require("teacher")
            if teacher is None: return
            return self.send_private_resource(ROOT / "examples" / (example.group(1) + ".ods"),
                                              "образец_" + example.group(1) + ".ods")
        if path == "/api/teacher/assessment-sheet":
            teacher = self.require("teacher")
            if teacher is None: return
            return self.send_private_resource(ROOT / "teacher" / "assessment-sheet.ods",
                                              "Оценочный_лист.ods")
        exercise_match = re.fullmatch(r"/api/exercises/(1[0-3]|[1-9])", path)
        if exercise_match:
            lesson = int(exercise_match.group(1))
            checked = {}
            actor = self.actor()
            if actor is not None and actor["role"] == "student":
                with self.db_connect() as db:
                    rows = db.execute(
                        "SELECT mission_id,answer_json,correct,checked_at "
                        "FROM mission_results WHERE user_id=? AND lesson=?",
                        (actor["id"],lesson)
                    ).fetchall()
                for row in rows:
                    task = next((t for t in task_set(lesson) if t["id"]==row["mission_id"]),None)
                    if task is None: continue
                    checked[row["mission_id"]] = {
                        **next(x for x in grade(lesson,{task["id"]:json.loads(row["answer_json"])})["results"]
                               if x["id"]==task["id"]),
                        "checked_at":row["checked_at"],
                    }
            return self.respond(200, {
                "lesson": lesson, "missions": public_tasks(lesson),
                "checked": checked
            })
        if path == "/api/progress":
            actor = self.require()
            if actor is None: return
            params = parse_qs(urlsplit(self.path).query)
            requested = params.get("user_id", [actor["id"]])[0]
            if requested != actor["id"] and actor["role"] != "teacher":
                return self.respond(403, {"error": "Чужой прогресс закрыт."})
            with self.db_connect() as db:
                selected = db.execute(
                    "SELECT id,username,display_name,group_name,role FROM users WHERE id=?",
                    (requested,)
                ).fetchone()
                if not selected or selected["role"] != "student":
                    return self.respond(404, {"error": "Ученик не найден."})
                data = load_progress(db, requested)
            return self.respond(200, {"student": dict(selected), **data})
        if path == "/api/teacher/progress":
            teacher = self.require("teacher")
            if teacher is None: return
            with self.db_connect() as db:
                students = db.execute(
                    "SELECT id,username,display_name,group_name,active FROM users "
                    "WHERE role='student' ORDER BY group_name,display_name"
                ).fetchall()
                data = []
                for item in students:
                    summary = load_progress(db, item["id"])["summary"]
                    data.append({**dict(item), **summary})
            return self.respond(200, {"students": data})
        if path == "/api/students":
            teacher = self.require("teacher")
            if teacher is None: return
            with self.db_connect() as db:
                rows = db.execute(
                    "SELECT * FROM users WHERE role='student' ORDER BY group_name,display_name"
                ).fetchall()
            return self.respond(200, [public_user(row) for row in rows])
        if path == "/api/submissions":
            actor = self.require()
            if actor is None: return
            with self.db_connect() as db:
                if actor["role"] == "teacher":
                    rows = db.execute(
                        "SELECT id,lesson,student,group_name,filename,size,created_at,user_id,"
                        "status,feedback,reviewed_at,reviewed_by,revision_of "
                        "FROM submissions ORDER BY created_at DESC,rowid DESC LIMIT 2000"
                    ).fetchall()
                else:
                    rows = db.execute(
                        "SELECT id,lesson,student,group_name,filename,size,created_at,user_id,"
                        "status,feedback,reviewed_at,reviewed_by,revision_of "
                        "FROM submissions WHERE user_id=? ORDER BY created_at DESC,rowid DESC LIMIT 500",
                        (actor["id"],)
                    ).fetchall()
            return self.respond(200, [dict(row) for row in rows])
        match = re.fullmatch(r"/api/submissions/([a-f0-9-]{36})/file", path)
        if match:
            actor = self.require()
            if actor is None: return
            with self.db_connect() as db:
                row = db.execute(
                    "SELECT stored,filename,user_id FROM submissions WHERE id=?",
                    (match.group(1),)
                ).fetchone()
            if row is None: return self.respond(404, {"error": "Работа не найдена."})
            if actor["role"] != "teacher" and actor["id"] != row["user_id"]:
                return self.respond(403, {"error": "Нет доступа к чужой работе."})
            file = (UPLOADS / row["stored"]).resolve()
            if not file.is_relative_to(UPLOADS.resolve()) or not file.is_file():
                return self.respond(404, {"error": "Файл не найден."})
            content = file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition",
                             "attachment; filename*=UTF-8''" + quote(row["filename"], safe=""))
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return
        if path.startswith("/api/"):
            return self.respond(404, {"error": "Адрес API не найден."})
        if self.is_blocked_static(path):
            return self.respond(404, {"error": "Не найдено."})
        return super().do_GET()

    def do_POST(self):
        path = unquote(urlsplit(self.path).path)
        if not self.same_origin(): return
        if path == "/api/auth/login":
            # Shared school IPs must not lock out an entire class.
            if not self.rate_limit("login-ip", limit=120): return
            try:
                payload = self.json_body()
                username = normalize_username(payload.get("username"))
                if not self.rate_limit("login-user:" + username, limit=10): return
                password = payload.get("password", "")
                with self.db_connect() as db:
                    row = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
                    good = row is not None and row["active"] and verify_password(password, row["password_hash"])
                    if not good:
                        return self.respond(401, {"error": "Неверный логин или пароль."})
                    token = secrets.token_urlsafe(32)
                    csrf = secrets.token_urlsafe(24)
                    db.execute("DELETE FROM sessions WHERE expires_at<=?", (int(time.time()),))
                    db.execute(
                        "INSERT INTO sessions(token_hash,user_id,csrf,expires_at) VALUES(?,?,?,?)",
                        (hashlib.sha256(token.encode()).hexdigest(), row["id"], csrf,
                         int(time.time()) + SESSION_LIFETIME)
                    )
                    db.commit()
                return self.respond(200, {"user": public_user(row), "csrf_token": csrf},
                                    self.set_cookie(token, SESSION_LIFETIME))
            except (ValueError, TypeError, json.JSONDecodeError):
                return self.respond(400, {"error": "Проверь данные для входа."})
        actor = self.require()
        if actor is None: return
        if not self.csrf_ok(actor): return
        if path == "/api/auth/logout":
            with self.db_connect() as db:
                db.execute("DELETE FROM sessions WHERE token_hash=?", (actor["token_hash"],))
                db.commit()
            return self.respond(200, {"ok": True}, self.set_cookie("", 0))
        if path == "/api/auth/change-password":
            try:
                data = self.json_body()
                current = data.get("current_password", "")
                proposed = data.get("new_password", "")
                if not verify_password(current, actor["password_hash"]):
                    return self.respond(400, {"error": "Текущий пароль неверен."})
                replacement = password_hash(proposed)
                with self.db_connect() as db:
                    db.execute("UPDATE users SET password_hash=?,must_change_password=0 WHERE id=?",
                               (replacement, actor["id"]))
                    db.execute("DELETE FROM sessions WHERE user_id=? AND token_hash<>?",
                               (actor["id"], actor["token_hash"]))
                    db.commit()
                return self.respond(200, {"ok": True})
            except (ValueError, TypeError, json.JSONDecodeError) as err:
                return self.respond(400, {"error": str(err)})
        if path == "/api/students/bulk":
            if actor["role"] != "teacher":
                return self.respond(403, {"error":"Только преподаватель создаёт аккаунты."})
            try:
                payload = self.json_body()
                items = payload.get("students")
                if not isinstance(items,list) or not 1<=len(items)<=40:
                    raise ValueError("Можно создать от 1 до 40 аккаунтов за один раз.")
                prepared = []
                seen = set()
                for item in items:
                    if not isinstance(item,dict):
                        raise ValueError("Неверная запись об ученике.")
                    username = normalize_username(item.get("username"))
                    display = clean(item.get("display_name"),100)
                    group = clean(item.get("group_name"),40)
                    if len(display)<2 or username in seen:
                        raise ValueError("Проверь имена и уникальность логинов.")
                    seen.add(username)
                    password = make_temp_password()
                    prepared.append((str(uuid.uuid4()),username,display,group,
                                     "student",password_hash(password),1,1,now_utc(),password))
                with self.db_connect() as db:
                    for entry in prepared:
                        db.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?)",entry[:9])
                    db.commit()
                return self.respond(201, {
                    "accounts":[{"username":row[1],"display_name":row[2],
                                  "group_name":row[3],"temporary_password":row[9]}
                                 for row in prepared]
                })
            except sqlite3.IntegrityError:
                return self.respond(409, {"error":"Один из логинов уже существует. Ничего не создано."})
            except (ValueError,TypeError,json.JSONDecodeError) as err:
                return self.respond(400, {"error":str(err)})
        if path == "/api/students":
            if actor["role"] != "teacher":
                return self.respond(403, {"error": "Только преподаватель создаёт аккаунты."})
            try:
                data = self.json_body()
                username = normalize_username(data.get("username"))
                display = clean(data.get("display_name"), 100)
                group = clean(data.get("group_name"), 40)
                if len(display) < 2:
                    raise ValueError("Укажи имя ученика или его учебный идентификатор.")
                temp = make_temp_password()
                with self.db_connect() as db:
                    db.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?)",
                               (str(uuid.uuid4()), username, display, group, "student",
                                password_hash(temp), 1, 1, now_utc()))
                    db.commit()
                return self.respond(201, {"username": username, "temporary_password": temp})
            except sqlite3.IntegrityError:
                return self.respond(409, {"error": "Такой логин уже существует."})
            except (ValueError, TypeError, json.JSONDecodeError) as err:
                return self.respond(400, {"error": str(err)})
        reset = re.fullmatch(r"/api/students/([a-f0-9-]{36})/reset-password", path)
        if reset:
            if actor["role"] != "teacher":
                return self.respond(403, {"error": "Только преподаватель сбрасывает пароли."})
            temp = make_temp_password()
            with self.db_connect() as db:
                cursor = db.execute(
                    "UPDATE users SET password_hash=?,must_change_password=1 WHERE id=? AND role='student'",
                    (password_hash(temp), reset.group(1))
                )
                if cursor.rowcount == 0:
                    return self.respond(404, {"error": "Ученик не найден."})
                db.execute("DELETE FROM sessions WHERE user_id=?", (reset.group(1),))
                db.commit()
            return self.respond(200, {"temporary_password": temp})
        toggle = re.fullmatch(r"/api/students/([a-f0-9-]{36})/set-active", path)
        if toggle:
            if actor["role"] != "teacher":
                return self.respond(403, {"error": "Недостаточно прав."})
            try:
                data = self.json_body()
                enabled = data.get("active")
                if not isinstance(enabled, bool):
                    raise ValueError("Ожидается логическое поле active.")
                with self.db_connect() as db:
                    cursor = db.execute(
                        "UPDATE users SET active=? WHERE id=? AND role='student'",
                        (int(enabled), toggle.group(1))
                    )
                    if cursor.rowcount == 0:
                        return self.respond(404, {"error": "Ученик не найден."})
                    if not enabled:
                        db.execute("DELETE FROM sessions WHERE user_id=?", (toggle.group(1),))
                    db.commit()
                return self.respond(200, {"ok": True})
            except (ValueError, json.JSONDecodeError) as err:
                return self.respond(400, {"error": str(err)})
        if path == "/api/progress/visit":
            if actor["role"] != "student":
                return self.respond(403, {"error": "Отмечать уроки могут только ученики."})
            try:
                payload = self.json_body()
                lesson = payload.get("lesson")
                if type(lesson) is not int or lesson not in range(1,14):
                    raise ValueError("Номер темы должен быть от 1 до 13.")
                with self.db_connect() as db:
                    db.execute(
                        "INSERT INTO lesson_visits(user_id,lesson,last_viewed) VALUES(?,?,?) "
                        "ON CONFLICT(user_id,lesson) DO UPDATE SET last_viewed=excluded.last_viewed",
                        (actor["id"], lesson, now_utc())
                    )
                    db.commit()
                return self.respond(200, {"ok": True,"lesson": lesson})
            except (ValueError,TypeError,json.JSONDecodeError) as err:
                return self.respond(400, {"error": str(err)})
        check = re.fullmatch(r"/api/exercises/(1[0-3]|[1-9])/check", path)
        if check:
            if actor["role"] != "student":
                return self.respond(403, {"error":"Проверка доступна только ученику."})
            if actor["must_change_password"]:
                return self.respond(403, {"error":"Сначала измени временный пароль."})
            if not self.rate_limit("missions:" + actor["id"],limit=80): return
            try:
                lesson = int(check.group(1))
                data = self.json_body()
                mission = data.get("mission_id")
                answer = data.get("answer")
                task = next((t for t in task_set(lesson) if t["id"]==mission),None)
                if task is None: raise ValueError("Неизвестное задание.")
                if len(json.dumps(answer,ensure_ascii=False)) > 2000:
                    raise ValueError("Ответ слишком длинный.")
                with self.db_connect() as db:
                    prior = db.execute(
                        "SELECT answer_json,correct,checked_at FROM mission_results "
                        "WHERE user_id=? AND lesson=? AND mission_id=?",
                        (actor["id"],lesson,mission)
                    ).fetchone()
                    if prior:
                        prior_answer = json.loads(prior["answer_json"])
                        result = next(item for item in grade(lesson,{mission:prior_answer})["results"]
                                      if item["id"]==mission)
                        return self.respond(200, {**result,"saved":True,
                              "already_checked":True,"checked_at":prior["checked_at"]})
                    result = next(item for item in grade(lesson,{mission:answer})["results"]
                                  if item["id"]==mission)
                    checked_at = now_utc()
                    try:
                        db.execute(
                            "INSERT INTO mission_results VALUES(?,?,?,?,?,?)",
                            (actor["id"],lesson,mission,
                             json.dumps(answer,ensure_ascii=False),int(result["correct"]),checked_at)
                        )
                        db.commit()
                    except sqlite3.IntegrityError:
                        return self.respond(409,{"error":"Ответ уже проверен; перезагрузи тренажёр."})
                return self.respond(200, {**result,"saved":True,
                        "already_checked":False,"checked_at":checked_at})
            except (ValueError,TypeError,json.JSONDecodeError) as err:
                return self.respond(400,{"error":str(err)})
        # Obsolete end-of-quiz submission is intentionally disabled: no retries.
        challenge = re.fullmatch(r"/api/exercises/(1[0-3]|[1-9])/submit", path)
        if challenge:
            return self.respond(410, {"error":"Используй поэтапную проверку заданий."})
        if False:
            if actor["role"] != "student":
                return self.respond(403, {"error": "Прогресс сохраняется в аккаунте ученика."})
            if actor["must_change_password"]:
                return self.respond(403, {"error": "Сначала измени временный пароль."})
            if not self.rate_limit("exercises:"+actor["id"], limit=35): return
            try:
                lesson = int(challenge.group(1))
                answers = self.json_body().get("answers")
                result = grade(lesson, answers)
                with self.db_connect() as db:
                    db.execute(
                        "INSERT INTO exercise_attempts VALUES(?,?,?,?,?,?,?,?)",
                        (str(uuid.uuid4()), actor["id"], lesson, result["score"],
                         result["total"], result["percent"],
                         json.dumps(answers,ensure_ascii=False), now_utc())
                    )
                    db.commit()
                return self.respond(200, {**result, "saved": True,
                                           "lesson": lesson})
            except (ValueError,TypeError,json.JSONDecodeError) as err:
                return self.respond(400, {"error": str(err)})
        review = re.fullmatch(r"/api/submissions/([a-f0-9-]{36})/review",path)
        if review:
            if actor["role"] != "teacher":
                return self.respond(403, {"error": "Только преподаватель проверяет работы."})
            try:
                payload = self.json_body()
                state = payload.get("status")
                comment = clean(payload.get("feedback",""),2000)
                if state not in ("revision","accepted"):
                    raise ValueError("Выбери «Зачтено» или «На доработку».")
                if state == "revision" and len(comment) < 3:
                    raise ValueError("Для доработки укажи замечания ученику.")
                with self.db_connect() as db:
                    row = db.execute(
                        "SELECT id,status FROM submissions WHERE id=?",
                        (review.group(1),)
                    ).fetchone()
                    if not row:
                        return self.respond(404, {"error": "Работа не найдена."})
                    if row["status"] != "submitted":
                        return self.respond(409, {
                            "error":"Эта попытка уже проверена. Открой новую отправку."
                        })
                    db.execute(
                        "UPDATE submissions SET status=?,feedback=?,reviewed_at=?,reviewed_by=? WHERE id=?",
                        (state,comment,now_utc(),actor["id"],review.group(1))
                    )
                    db.commit()
                return self.respond(200, {
                    "ok":True,"id":review.group(1),"status":state,
                    "feedback":comment
                })
            except (ValueError,TypeError,json.JSONDecodeError) as err:
                return self.respond(400, {"error":str(err)})
        if path == "/api/submissions":
            if actor["role"] != "student":
                return self.respond(403, {"error": "Сдача работ доступна ученикам."})
            if actor["must_change_password"]:
                return self.respond(403, {"error": "Сначала измени временный пароль в личном кабинете."})
            if not self.rate_limit("upload", limit=8): return
            try:
                fields, (filename, content) = parse_multipart(self)
                lesson = int(fields.get("lesson_id", 0))
                if lesson not in range(1, 14):
                    raise ValueError("Неизвестная тема.")
                check_upload(filename, content)
                with self.db_connect() as db:
                    previous = db.execute(
                        "SELECT id,status FROM submissions WHERE user_id=? AND lesson=? "
                        "ORDER BY created_at DESC,rowid DESC LIMIT 1",
                        (actor["id"],lesson)
                    ).fetchone()
                if previous and previous["status"] == "accepted":
                    return self.respond(409, {"error": "Работа уже зачтена преподавателем."})
                if previous and previous["status"] == "submitted":
                    return self.respond(409, {
                        "error": "Предыдущая работа ещё проверяется. Дождись решения преподавателя."
                    })
                revision_of = previous["id"] if previous and previous["status"] == "revision" else None
                sid = str(uuid.uuid4())
                stored = sid + Path(filename).suffix.lower()
                with (UPLOADS / stored).open("xb") as file:
                    file.write(content)
                try:
                    with self.db_connect() as db:
                        db.execute(
                            "INSERT INTO submissions(id,lesson,student,group_name,"
                            "filename,stored,size,created_at,user_id,status,feedback,revision_of) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            (sid, lesson, actor["display_name"], actor["group_name"],
                             filename, stored, len(content), now_utc(), actor["id"],
                             "submitted", "", revision_of)
                        )
                        db.commit()
                except Exception:
                    (UPLOADS / stored).unlink(missing_ok=True)
                    raise
                return self.respond(201, {
                    "id": sid, "filename": filename, "status": "submitted",
                    "revision_of": revision_of, "ok": True
                })
            except (ValueError, TypeError) as err:
                return self.respond(400, {"error": str(err)})
            except Exception:
                return self.respond(500, {"error": "Не удалось сохранить работу."})
        return self.respond(404, {"error": "Неизвестная операция."})

def create_server(host="127.0.0.1", port=8000):
    if DEMO_MODE and host not in ("127.0.0.1", "::1", "localhost"):
        raise RuntimeError("Тестовый аккаунт разрешён только на локальном компьютере.")
    init_storage()
    server = ThreadingHTTPServer((host, port), Handler)
    server.attempt_lock = threading.Lock()
    server.attempts = {}
    return server

def main():
    host = os.environ.get("OFFICE_HOST", "127.0.0.1")
    port = int(os.environ.get("OFFICE_PORT", "8000"))
    server = create_server(host, port)
    print("Office Class: http://%s:%d" % (host, server.server_port))
    if DEMO_MODE:
        print("ЛОКАЛЬНЫЙ ДЕМО-РЕЖИМ: вход преподавателя %s / %s" %
              (DEMO_LOGIN, DEMO_PASSWORD))
        print("Не используйте демонстрационный аккаунт на публичном сайте.")
    else:
        print("Начальный логин преподавателя задаётся переменными OFFICE_ADMIN_USERNAME/PASSWORD.")
    if not SECURE_COOKIES:
        print("ВНИМАНИЕ: защищённая cookie отключена. Для HTTPS задайте OFFICE_SECURE_COOKIES=1.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nСервер остановлен.")
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
