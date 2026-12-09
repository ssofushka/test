"""Integration checks for the simple Office Class submission backend."""
import http.client
import io
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

import server


def workbook_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        archive.writestr("content.xml", "<office:document/>")
    return buf.getvalue()


def multipart_form(fields, filename, content):
    boundary = "OfficeClassTestBoundary1234"
    out = bytearray()
    for key, value in fields.items():
        out += (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n"
            f"\r\n{value}\r\n"
        ).encode("utf-8")
    out += (
        f"--{boundary}\r\n"
        f"Content-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8")
    out += content + b"\r\n" + f"--{boundary}--\r\n".encode("utf-8")
    return bytes(out), f"multipart/form-data; boundary={boundary}"


class SubmissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = (server.STORAGE, server.UPLOADS, server.DATABASE, server.TEACHER_TOKEN)
        cls.folder = tempfile.TemporaryDirectory()
        server.STORAGE = Path(cls.folder.name)
        server.UPLOADS = server.STORAGE / "uploads"
        server.DATABASE = server.STORAGE / "database.sqlite3"
        server.TEACHER_TOKEN = "this-is-an-integration-test-teacher-key"
        cls.http = server.create_server("127.0.0.1", 0)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join(timeout=3)
        server.STORAGE, server.UPLOADS, server.DATABASE, server.TEACHER_TOKEN = cls.old
        cls.folder.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.http.server_port, timeout=5)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        data = response.read()
        status = response.status
        hdr = dict(response.getheaders())
        connection.close()
        return status, data, hdr

    def test_health(self):
        status, body, _ = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["uploads"])

    def test_rejects_bad_file_type(self):
        with self.assertRaises(ValueError):
            server.check_file("my-work.exe", b"some content")
        with self.assertRaises(ValueError):
            server.check_file("fake.ods", b"plain text")

    def test_submit_teacher_list_and_download(self):
        content = workbook_bytes()
        body, ctype = multipart_form({
            "student": "Учебный участник",
            "group_name": "А",
            "lesson_id": "7",
        }, "Решение.ods", content)
        code, result, _ = self.request(
            "POST", "/api/submissions", body=body,
            headers={"Content-Type": ctype, "Content-Length": str(len(body))}
        )
        self.assertEqual(code, 201, result.decode("utf-8"))
        submission = json.loads(result)
        sid = submission["id"]
        auth = {"Authorization": "Bearer " + server.TEACHER_TOKEN}
        status, _, _ = self.request("GET", "/api/submissions")
        self.assertEqual(status, 401)
        status, response, _ = self.request("GET", "/api/submissions", headers=auth)
        self.assertEqual(status, 200)
        rows = json.loads(response)
        self.assertEqual(rows[0]["lesson"], 7)
        self.assertEqual(rows[0]["student"], "Учебный участник")
        status, file_content, headers = self.request(
            "GET", f"/api/submissions/{sid}/file", headers=auth
        )
        self.assertEqual(status, 200)
        self.assertEqual(file_content, content)
        self.assertIn("attachment", headers.get("Content-Disposition", ""))
        status, _, _ = self.request("GET", f"/api/submissions/{sid}/file")
        self.assertEqual(status, 401)

    def test_public_home_is_accessible(self):
        code, data, _ = self.request("GET", "/index.html")
        self.assertEqual(code, 200)
        self.assertIn(b"OFFICE", data)

    def test_internal_files_blocked(self):
        for path in ("/server.py", "/assets/lab-original.zip", "/.github/workflows/lab-icons.yml"):
            code, _, _ = self.request("GET", path)
            self.assertEqual(code, 404, path)


if __name__ == "__main__":
    unittest.main()
