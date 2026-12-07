#!/usr/bin/env python3
"""Bulk-upload prepared learning files to the running Office Class server.

Environment:
    OFFICE_TEACHER_TOKEN=... python scripts/import_materials.py
"""
from __future__ import annotations

import json
import mimetypes
import os
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "prepared"
COURSE = ROOT / "public" / "data" / "course.json"
URL = os.environ.get("OFFICE_URL", "http://127.0.0.1:8000")
TOKEN = os.environ.get("OFFICE_TEACHER_TOKEN", "")


def upload(id_: int, kind: str, file: Path):
    boundary = "Office-" + uuid.uuid4().hex
    b = boundary.encode()
    chunks = []
    fields = {"lesson_id": str(id_), "kind": kind}
    for key, value in fields.items():
        chunks.extend([b"--" + b + b"\r\n",
                      f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode(),
                      value.encode(), b"\r\n"])
    content = file.read_bytes()
    chunks.extend([
        b"--" + b + b"\r\n",
        f'Content-Disposition: form-data; name="file"; filename="{file.name}"\r\n'.encode("utf-8"),
        b"Content-Type: application/octet-stream\r\n\r\n",
        content, b"\r\n", b"--" + b + b"--\r\n"
    ])
    body = b"".join(chunks)
    request = Request(URL + "/api/materials", data=body, method="POST",
                      headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                               "Authorization": "Bearer " + TOKEN})
    with urlopen(request, timeout=60) as response:
        return response.status


def main():
    if not TOKEN:
        raise SystemExit("Set OFFICE_TEACHER_TOKEN first.")
    if not SOURCE.is_dir():
        raise SystemExit("Run scripts/prepare_materials.py first.")
    lessons = json.loads(COURSE.read_text(encoding="utf-8"))["lessons"]
    for lesson in lessons:
        id_ = lesson["id"]
        mapping = lesson["source"]
        for key, kind in [("presentation", "slides"), ("assignment", "assignment"),
                          ("template", "template"), ("example", "example")]:
            original = mapping.get(key)
            if not original:
                continue
            filename = Path(original).stem + ".pdf" if kind == "slides" else original
            file = SOURCE / filename
            if not file.exists():
                print("Missing:", file.name)
                continue
            try:
                upload(id_, kind, file)
                print("Uploaded:", id_, kind, filename)
            except Exception as exc:
                print("Failed:", id_, kind, exc)
        if id_ == 13:
            topics = SOURCE / "Проект-Дашборд_банк-тем.pdf"
            if topics.exists():
                upload(id_, "topics", topics)
    print("Done. Refresh your browser.")


if __name__ == "__main__":
    main()
