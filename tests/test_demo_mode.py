"""Verify the documented demo login actually gets created and cannot bind publicly."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class DemoBootstrapTests(unittest.TestCase):
    def test_demo_teacher_account_bootstraps_only_on_loopback(self):
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ)
            env.update({
                "OFFICE_DEMO_MODE": "1",
                "OFFICE_DATA_DIR": folder,
                "OFFICE_ADMIN_USERNAME": "teacher-demo",
                "OFFICE_ADMIN_PASSWORD": "DemoTeacher2026!",
                "OFFICE_SECURE_COOKIES": "0",
            })
            script = """
import server
from pathlib import Path
assert server.DEMO_MODE
http = server.create_server('127.0.0.1', 0)
try:
    with server.sqlite3.connect(server.DATABASE) as db:
        user, hashed = db.execute(
            "SELECT username,password_hash FROM users WHERE role='teacher'"
        ).fetchone()
    assert user == 'teacher-demo'
    assert server.verify_password('DemoTeacher2026!', hashed)
    assert 'DemoTeacher2026!' not in hashed
finally:
    http.server_close()
try:
    server.create_server('0.0.0.0', 0)
except RuntimeError:
    pass
else:
    raise AssertionError('Demo mode must never bind a public interface')
"""
            result = subprocess.run(
                [sys.executable, "-c", script],
                cwd=Path(__file__).resolve().parents[1],
                env=env, capture_output=True, text=True, timeout=20
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
