"""Integration checks for submission upload, authorization and materials API.

Run: python -m unittest discover -s tests -v
"""
import http.client
import json
import tempfile
import threading
import unittest
import uuid
from pathlib import Path

import server


def form(parts, file_bytes=b"spreadsheet file", name="result.ods"):
    boundary = "test" + uuid.uuid4().hex
    body = bytearray()
    for k, v in parts.items():
        body.extend(("--" + boundary + "\r\nContent-Disposition: form-data; name=\"" +
                     k + "\"\r\n\r\n" + str(v) + "\r\n").encode())
    body.extend(("--" + boundary + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"" +
                 name + "\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode())
    body.extend(file_bytes)
    body.extend(("\r\n--" + boundary + "--\r\n").encode())
    return bytes(body), "multipart/form-data; boundary=" + boundary


class APIIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        temp = Path(cls.tmp.name)
        cls.originals = (server.PRIVATE, server.UPLOADS, server.DATABASE,
                         server.MEDIA_ROOT, server.MEDIA_INDEX, server.TEACHER_TOKEN)
        server.PRIVATE = temp / "private"
        server.UPLOADS = server.PRIVATE / "submissions"
        server.DATABASE = server.PRIVATE / "office.sqlite3"
        server.MEDIA_ROOT = temp / "public" / "media"
        server.MEDIA_INDEX = server.PRIVATE / "media.json"
        server.TEACHER_TOKEN = "secret-integration-test"
        server.init_storage()
        cls.http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.http.attempts = {}
        cls.worker = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.worker.join(timeout=3)
        (server.PRIVATE, server.UPLOADS, server.DATABASE,
         server.MEDIA_ROOT, server.MEDIA_INDEX, server.TEACHER_TOKEN) = cls.originals
        cls.tmp.cleanup()

    def request(self, method, url, body=None, headers=None):
        client = http.client.HTTPConnection("127.0.0.1", self.http.server_port, timeout=10)
        client.request(method, url, body=body, headers=headers or {})
        response = client.getresponse()
        payload = response.read()
        status = response.status
        resp_headers = dict(response.getheaders())
        client.close()
        return status, payload, resp_headers

    def test_submit_and_teacher_access(self):
        body, typ = form({"student": "Ученик 1", "group_name": "А", "lesson_id": "7"})
        status, content, _ = self.request("POST", "/api/submissions", body,
                                          {"Content-Type": typ})
        self.assertEqual(status, 201)
        created = json.loads(content)
        self.assertEqual(created["filename"], "result.ods")
        status, _, _ = self.request("GET", "/api/submissions")
        self.assertEqual(status, 401)
        token = {"Authorization": "Bearer secret-integration-test"}
        status, content, _ = self.request("GET", "/api/submissions", headers=token)
        self.assertEqual(status, 200)
        rows = json.loads(content)
        self.assertEqual(rows[0]["id"], created["id"])
        status, payload, _ = self.request("GET", "/api/submissions/" + created["id"] + "/file", headers=token)
        self.assertEqual(status, 200)
        self.assertEqual(payload, b"spreadsheet file")

    def test_reject_unsafe_file(self):
        body, typ = form({"student": "Тест", "lesson_id": 8}, name="program.exe")
        status, content, _ = self.request("POST", "/api/submissions", body, {"Content-Type": typ})
        self.assertEqual(status, 400)
        self.assertIn("ODS", json.loads(content)["error"])

    def test_media_requires_teacher(self):
        body, typ = form({"lesson_id": 10, "kind": "slides"}, b"%PDF-1.4", "lesson.pdf")
        status, _, _ = self.request("POST", "/api/materials", body, {"Content-Type": typ})
        self.assertEqual(status, 401)
        status, content, _ = self.request("POST", "/api/materials", body,
                                          {"Content-Type": typ, "Authorization": "Bearer secret-integration-test"})
        self.assertEqual(status, 201)
        self.assertEqual(json.loads(content)["url"], "/media/10/slides.pdf")
        status, content, _ = self.request("GET", "/api/media")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(content)["10"]["slides"]["filename"], "lesson.pdf")


if __name__ == "__main__":
    unittest.main()
