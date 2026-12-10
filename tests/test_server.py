"""End-to-end tests for role-based Office Class accounts and submissions."""
import http.client
import io
import json
import tempfile
import threading
import unittest
import uuid
import zipfile
from pathlib import Path
import server

def sample_ods():
    f=io.BytesIO()
    with zipfile.ZipFile(f,"w") as archive:
        archive.writestr("mimetype","application/vnd.oasis.opendocument.spreadsheet")
        archive.writestr("content.xml","<office:document/>")
    return f.getvalue()

def multipart(fields,filename,content):
    boundary="OfficeClassBoundary12345"
    result=bytearray()
    for key,value in fields.items():
        result+=f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
    result+=f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
    result+=content+b"\r\n"+f"--{boundary}--\r\n".encode()
    return bytes(result),f"multipart/form-data; boundary={boundary}"

class AccountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before=(server.STORAGE,server.UPLOADS,server.DATABASE,server.ADMIN_USERNAME,server.ADMIN_PASSWORD,server.SECURE_COOKIES)
        cls.folder=tempfile.TemporaryDirectory()
        server.STORAGE=Path(cls.folder.name)
        server.UPLOADS=server.STORAGE/"uploads"
        server.DATABASE=server.STORAGE/"submissions.sqlite3"
        server.ADMIN_USERNAME="teacher"
        server.ADMIN_PASSWORD="TeacherOnlyPassword_2026"
        server.SECURE_COOKIES=False
        cls.http=server.create_server("127.0.0.1",0)
        cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join(timeout=3)
        (server.STORAGE,server.UPLOADS,server.DATABASE,server.ADMIN_USERNAME,server.ADMIN_PASSWORD,server.SECURE_COOKIES)=cls.before
        cls.folder.cleanup()

    def req(self,method,path,body=None,headers=None):
        con=http.client.HTTPConnection("127.0.0.1",self.http.server_port,timeout=8)
        con.request(method,path,body=body,headers=headers or {})
        response=con.getresponse()
        content=response.read()
        result=(response.status,content,dict(response.getheaders()))
        con.close()
        return result

    def json_call(self,method,path,value=None,cookie=None,csrf=None):
        headers={"Content-Type":"application/json"}
        if cookie:headers["Cookie"]=cookie
        if csrf:headers["X-CSRF-Token"]=csrf
        if method=="GET":return self.req(method,path,headers=headers)
        raw=json.dumps(value or {},ensure_ascii=False).encode("utf-8")
        headers["Content-Length"]=str(len(raw))
        return self.req(method,path,raw,headers)

    def signin(self,username,password):
        code,raw,headers=self.json_call("POST","/api/auth/login",{
            "username":username,"password":password
        })
        result=json.loads(raw)
        self.assertEqual(code,200,result)
        cookie=headers["Set-Cookie"].split(";",1)[0]
        self.assertIn("HttpOnly",headers["Set-Cookie"])
        self.assertIn("SameSite=Strict",headers["Set-Cookie"])
        return cookie,result["csrf_token"],result["user"]

    def teacher(self):
        return self.signin("teacher",server.ADMIN_PASSWORD)

    def make_student(self,teacher_cookie,teacher_csrf):
        username="student"+uuid.uuid4().hex[:8]
        status,body,_=self.json_call("POST","/api/students",{
            "username":username,"display_name":"Учебный участник","group_name":"10А"
        },teacher_cookie,teacher_csrf)
        self.assertEqual(status,201,body)
        data=json.loads(body)
        self.assertEqual(username,data["username"])
        self.assertTrue(len(data["temporary_password"])>=15)
        return username,data["temporary_password"]

    def test_password_hash_not_plaintext(self):
        with server.sqlite3.connect(server.DATABASE) as db:
            value=db.execute("SELECT password_hash FROM users WHERE username='teacher'").fetchone()[0]
        self.assertNotIn(server.ADMIN_PASSWORD,value)
        self.assertTrue(server.verify_password(server.ADMIN_PASSWORD,value))
        self.assertFalse(server.verify_password("wrong",value))

    def test_login_requires_authentication_and_csrf(self):
        code,_,_=self.req("GET","/api/auth/me")
        self.assertEqual(code,401)
        code,_,_=self.json_call("POST","/api/auth/login",{
            "username":"teacher","password":"incorrect"
        })
        self.assertEqual(code,401)
        cookie,csrf,user=self.teacher()
        self.assertEqual(user["role"],"teacher")
        code,body,_=self.json_call("POST","/api/students",{
            "username":"student123","display_name":"Student"
        },cookie)
        self.assertEqual(code,403,body)
        code,body,_=self.json_call("GET","/api/auth/me",cookie=cookie)
        self.assertEqual(code,200,body)
        self.assertEqual(json.loads(body)["csrf_token"],csrf)

    def test_upload_requires_student_account_and_password_change(self):
        teacher_cookie,teacher_csrf,_=self.teacher()
        username,temporary=self.make_student(teacher_cookie,teacher_csrf)
        student_cookie,student_csrf,student=self.signin(username,temporary)
        self.assertEqual(student["role"],"student")
        self.assertTrue(student["must_change_password"])
        code,_,_=self.json_call("GET","/api/students",cookie=student_cookie)
        self.assertEqual(code,403)
        data=sample_ods()
        body,ctype=multipart({"lesson_id":"7"},"Работа.ods",data)
        h={"Content-Type":ctype,"Content-Length":str(len(body)),"Cookie":student_cookie,"X-CSRF-Token":student_csrf}
        status,response,_=self.req("POST","/api/submissions",body,h)
        self.assertEqual(status,403,response)
        code,result,_=self.json_call("POST","/api/auth/change-password",{
            "current_password":temporary,"new_password":"NewStrongStudentPassword_2026"
        },student_cookie,student_csrf)
        self.assertEqual(code,200,result)
        status,result,_=self.req("POST","/api/submissions",body,h)
        self.assertEqual(status,201,result)
        submission=json.loads(result)
        sid=submission["id"]
        code,body,_=self.json_call("GET","/api/submissions",cookie=student_cookie)
        self.assertEqual(code,200,body)
        student_rows=json.loads(body)
        self.assertEqual(len(student_rows),1)
        self.assertEqual(student_rows[0]["lesson"],7)
        self.assertEqual(student_rows[0]["group_name"],"10А")
        self.assertEqual(student_rows[0]["student"],"Учебный участник")
        status,file_data,_=self.req("GET",f"/api/submissions/{sid}/file",headers={"Cookie":student_cookie})
        self.assertEqual(status,200)
        self.assertEqual(file_data,data)
        status,_,_=self.json_call("GET","/api/submissions",cookie=teacher_cookie)
        self.assertEqual(status,200)
        other_username,other_temp=self.make_student(teacher_cookie,teacher_csrf)
        other_cookie,_,_=self.signin(other_username,other_temp)
        status,_,_=self.req("GET",f"/api/submissions/{sid}/file",headers={"Cookie":other_cookie})
        self.assertEqual(status,403)
        status,admin_download,_=self.req("GET",f"/api/submissions/{sid}/file",headers={"Cookie":teacher_cookie})
        self.assertEqual(status,200)
        self.assertEqual(admin_download,data)

    def test_reset_and_disable_accounts(self):
        teacher_cookie,teacher_csrf,_=self.teacher()
        username,temporary=self.make_student(teacher_cookie,teacher_csrf)
        student_cookie,_,_=self.signin(username,temporary)
        with server.sqlite3.connect(server.DATABASE) as db:
            sid=db.execute("SELECT id FROM users WHERE username=?",(username,)).fetchone()[0]
        code,body,_=self.json_call("POST",f"/api/students/{sid}/reset-password",{},teacher_cookie,teacher_csrf)
        self.assertEqual(code,200,body)
        new_temp=json.loads(body)["temporary_password"]
        self.assertNotEqual(temporary,new_temp)
        status,_,_=self.json_call("GET","/api/auth/me",cookie=student_cookie)
        self.assertEqual(status,401)
        code,body,_=self.json_call("POST",f"/api/students/{sid}/set-active",{"active":False},teacher_cookie,teacher_csrf)
        self.assertEqual(code,200,body)
        status,_,_=self.json_call("POST","/api/auth/login",{"username":username,"password":new_temp})
        self.assertEqual(status,401)

    def test_logout_revokes_session(self):
        teacher_cookie,csrf,_=self.teacher()
        code,_,_=self.json_call("POST","/api/auth/logout",{},teacher_cookie,csrf)
        self.assertEqual(code,200)
        code,_,_=self.json_call("GET","/api/auth/me",cookie=teacher_cookie)
        self.assertEqual(code,401)

    def test_published_slide_image_can_be_viewed_without_login(self):
        path = "/slides/01/001.webp"
        status, content, headers = self.req("GET", path)
        self.assertEqual(status, 200)
        self.assertGreater(len(content), 500)
        self.assertEqual(content[:4], b"RIFF")
        self.assertEqual(content[8:12], b"WEBP")
        header_values = {key.lower(): value for key, value in headers.items()}
        self.assertIn("image/webp", header_values.get("content-type", ""))
        self.assertIn("max-age", header_values.get("cache-control", ""))

    def test_examples_are_teacher_only_and_static_paths_blocked(self):
        for path in ("/examples/01.ods", "/x/../examples/01.ods",
                     "/teacher/assessment-sheet.ods", "/examples/",
                     "/teacher/"):
            status, _, _ = self.req("GET", path)
            self.assertEqual(status, 404, path)
            status, _, _ = self.req("HEAD", path)
            self.assertEqual(status, 404, path)
        status, _, _ = self.req("GET", "/api/examples/01.ods")
        self.assertEqual(status, 401)
        teacher_cookie, teacher_csrf, _ = self.teacher()
        username, temporary = self.make_student(teacher_cookie, teacher_csrf)
        student_cookie, _, _ = self.signin(username, temporary)
        status, _, _ = self.req("GET", "/api/examples/01.ods",
                                headers={"Cookie": student_cookie})
        self.assertEqual(status, 403)
        status, content, headers = self.req(
            "GET", "/api/examples/01.ods", headers={"Cookie": teacher_cookie}
        )
        self.assertEqual(status, 200)
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(content)))
        self.assertIn("attachment", headers.get("Content-Disposition", ""))
        status, rubric, _ = self.req(
            "GET", "/api/teacher/assessment-sheet", headers={"Cookie": teacher_cookie}
        )
        self.assertEqual(status, 200)
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(rubric)))
        student_html = Path("index.html").read_text(encoding="utf-8")
        self.assertNotIn("examples/", student_html)
        self.assertNotIn("teacher/assessment-sheet.ods", student_html)

    def test_demo_cannot_bind_public_interface(self):
        original = server.DEMO_MODE
        try:
            server.DEMO_MODE = True
            with self.assertRaises(RuntimeError):
                server.create_server("0.0.0.0", 0)
        finally:
            server.DEMO_MODE = original

    def test_no_open_self_registration_or_code_download(self):
        code,_,_=self.json_call("POST","/api/auth/register",{"username":"bad"})
        self.assertEqual(code,401)  # Unknown private POST requires authentication.
        for path in ("/server.py","/.github/workflows/test-office-class-site.yml"):
            status,_,_=self.req("GET",path)
            self.assertEqual(status,404,path)
        for path in ("/index.html","/login.html","/account.html","/teacher.html"):
            status,_,_=self.req("GET",path)
            self.assertEqual(status,200,path)

if __name__=="__main__":
    unittest.main()
