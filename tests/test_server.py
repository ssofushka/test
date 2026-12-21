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

    def test_original_powerpoint_slide_files_are_public(self):
        # Original PowerPoint remains downloadable; previews are generated
        # on the user's own computer to preserve exact font metrics.
        status, content, headers = self.req("GET", "/pptx/01.pptx")
        self.assertEqual(status, 200)
        self.assertTrue(content.startswith(b"PK\x03\x04"))
        import zipfile
        import io
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(content)))
        image = server.ROOT / "slides" / "powerpoint" / "01" / "001.png"
        if image.is_file():
            status, content, headers = self.req("GET", "/slides/powerpoint/01/001.png")
            self.assertEqual(status, 200)
            self.assertTrue(content.startswith(b"\x89PNG\r\n\x1a\n"))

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

    def test_interactive_missions_are_checked_once_and_persisted_after_relogin(self):
        import course_exercises
        teacher_cookie, teacher_csrf, _ = self.teacher()
        name, initial = self.make_student(teacher_cookie, teacher_csrf)
        student_cookie, csrf, student = self.signin(name, initial)
        code, raw, _ = self.req("GET", "/api/exercises/7",headers={"Cookie":student_cookie})
        self.assertEqual(code,200,raw)
        payload = json.loads(raw)
        self.assertGreaterEqual(len(payload["missions"]),3)
        self.assertTrue(all("solution" not in m for m in payload["missions"]))
        self.assertEqual(payload["checked"],{})
        first = course_exercises.task_set(7)[0]
        right = course_exercises.solution(first)
        code,raw,_=self.json_call("POST","/api/exercises/7/check",
            {"mission_id":first["id"],"answer":right},student_cookie,csrf)
        self.assertEqual(code,403,raw)  # temporary password
        code,raw,_=self.json_call("POST","/api/auth/change-password",
            {"current_password":initial,"new_password":"NewPasswordForInteractive2026"},
            student_cookie,csrf)
        self.assertEqual(code,200,raw)
        code,raw,_=self.json_call("POST","/api/progress/visit",{"lesson":7},
            student_cookie,csrf)
        self.assertEqual(code,200,raw)
        code,raw,_=self.json_call("POST","/api/exercises/7/check",
            {"mission_id":first["id"],"answer":right},student_cookie,csrf)
        self.assertEqual(code,200,raw)
        result=json.loads(raw)
        self.assertTrue(result["correct"])
        self.assertTrue(result["saved"])
        self.assertFalse(result["already_checked"])
        # A second POST returns the saved result, never overwriting it.
        code,raw,_=self.json_call("POST","/api/exercises/7/check",
            {"mission_id":first["id"],"answer":[-1]},student_cookie,csrf)
        self.assertEqual(code,200,raw)
        self.assertTrue(json.loads(raw)["correct"])
        self.assertTrue(json.loads(raw)["already_checked"])
        code,raw,_=self.json_call("GET","/api/exercises/7",cookie=student_cookie)
        self.assertEqual(code,200,raw)
        self.assertIn(first["id"],json.loads(raw)["checked"])
        self.assertTrue(json.loads(raw)["checked"][first["id"]]["correct"])
        code,raw,_=self.json_call("GET","/api/progress",cookie=student_cookie)
        self.assertEqual(code,200,raw)
        lesson=json.loads(raw)["lessons"][6]
        self.assertTrue(lesson["visited"])
        self.assertEqual(lesson["missions_checked"],1)
        self.assertEqual(lesson["missions_correct"],1)
        self.assertLess(lesson["last_percent"],100)
        # Finish remaining missions: include one intentionally incorrect answer.
        for task in course_exercises.task_set(7)[1:]:
            answer=course_exercises.solution(task)
            if task["id"]=="number":answer=-111
            code,raw,_=self.json_call("POST","/api/exercises/7/check",
                {"mission_id":task["id"],"answer":answer},student_cookie,csrf)
            self.assertEqual(code,200,raw)
        code,raw,_=self.json_call("GET","/api/progress",cookie=student_cookie)
        lesson=json.loads(raw)["lessons"][6]
        self.assertTrue(lesson["missions_finished"])
        self.assertEqual(lesson["missions_checked"],len(course_exercises.task_set(7)))
        self.assertEqual(lesson["missions_correct"],len(course_exercises.task_set(7))-1)
        self.assertGreaterEqual(json.loads(raw)["summary"]["trained"],1)
        # Switching users cannot see another's results.
        other_name,other_temp=self.make_student(teacher_cookie,teacher_csrf)
        other_cookie,_,_=self.signin(other_name,other_temp)
        code,raw,_=self.json_call("GET","/api/exercises/7",cookie=other_cookie)
        self.assertEqual(code,200)
        self.assertEqual(json.loads(raw)["checked"],{})
        code,_,_=self.json_call("GET","/api/progress?user_id="+student["id"],cookie=other_cookie)
        self.assertEqual(code,403)
        code,_,_=self.json_call("GET","/api/progress?user_id="+student["id"],cookie=teacher_cookie)
        self.assertEqual(code,200)
        code,_,_=self.json_call("POST","/api/exercises/7/submit",
                              {"answers":{}},student_cookie,csrf)
        self.assertEqual(code,410)
        code,_,_=self.json_call("POST","/api/auth/logout",{},student_cookie,csrf)
        self.assertEqual(code,200)
        fresh_cookie,_,_=self.signin(name,"NewPasswordForInteractive2026")
        code,raw,_=self.json_call("GET","/api/exercises/7",cookie=fresh_cookie)
        self.assertEqual(code,200)
        self.assertEqual(len(json.loads(raw)["checked"]),len(course_exercises.task_set(7)))

    def test_revision_feedback_new_upload_and_acceptance_survive_relogin(self):
        tc,tcsrf,_=self.teacher()
        username,temporary=self.make_student(tc,tcsrf)
        cookie,csrf,_=self.signin(username,temporary)
        code,_,_=self.json_call("POST","/api/auth/change-password",{
            "current_password":temporary,"new_password":"SchoolRevisionPassword2026"
        },cookie,csrf)
        self.assertEqual(code,200)
        content=sample_ods()
        body,ctype=multipart({"lesson_id":"3"},"first.ods",content)
        headers={"Content-Type":ctype,"Content-Length":str(len(body)),
                 "Cookie":cookie,"X-CSRF-Token":csrf}
        status,response,_=self.req("POST","/api/submissions",body,headers)
        self.assertEqual(status,201,response)
        first=json.loads(response)["id"]
        # Submitting a second version while pending must not replace the first.
        status,_,_=self.req("POST","/api/submissions",body,headers)
        self.assertEqual(status,409)
        # Student cannot make grading decisions.
        status,_,_=self.json_call("POST",f"/api/submissions/{first}/review",
                                  {"status":"accepted"},cookie,csrf)
        self.assertEqual(status,403)
        # Teacher must give a meaningful comment when requesting changes.
        status,_,_=self.json_call("POST",f"/api/submissions/{first}/review",
                                  {"status":"revision","feedback":""},tc,tcsrf)
        self.assertEqual(status,400)
        feedback="Проверь ссылки в формулах и пересчитай среднее по каждому ученику."
        status,response,_=self.json_call("POST",f"/api/submissions/{first}/review",
                                          {"status":"revision","feedback":feedback},tc,tcsrf)
        self.assertEqual(status,200,response)
        # The feedback is persisted and visible under the student's own account.
        status,response,_=self.json_call("GET","/api/progress",cookie=cookie)
        self.assertEqual(status,200,response)
        p=json.loads(response)["lessons"][2]
        self.assertEqual(p["submission_status"],"revision")
        self.assertEqual(p["submission_feedback"],feedback)
        status,response,_=self.json_call("GET","/api/submissions",cookie=cookie)
        self.assertEqual(status,200,response)
        self.assertEqual(json.loads(response)[0]["feedback"],feedback)
        second_body,second_type=multipart({"lesson_id":"3"},"fixed.ods",content)
        updated_headers={"Content-Type":second_type,"Content-Length":str(len(second_body)),
                          "Cookie":cookie,"X-CSRF-Token":csrf}
        status,response,_=self.req("POST","/api/submissions",second_body,updated_headers)
        self.assertEqual(status,201,response)
        second=json.loads(response)
        self.assertEqual(second["revision_of"],first)
        status,response,_=self.json_call("POST",f"/api/submissions/{second['id']}/review",
                {"status":"accepted","feedback":"Все формулы верные, зачёт."},tc,tcsrf)
        self.assertEqual(status,200,response)
        status,_,_=self.req("POST","/api/submissions",body,headers)
        self.assertEqual(status,409) # accepted work must not be overwritten
        status,response,_=self.json_call("GET","/api/progress",cookie=cookie)
        self.assertEqual(status,200,response)
        latest=json.loads(response)["lessons"][2]
        self.assertEqual(latest["submission_status"],"accepted")
        self.assertEqual(latest["submission_count"],2)
        # Existing old attempt still has feedback, latest accepted is distinct.
        status,response,_=self.json_call("GET","/api/submissions",cookie=cookie)
        entries=json.loads(response)
        self.assertEqual(len([x for x in entries if x["lesson"]==3]),2)
        self.assertTrue(any(x["status"]=="revision" for x in entries))
        self.assertTrue(any(x["status"]=="accepted" for x in entries))
        # Cookie sign-out and sign-in do not erase database progress.
        code,_,_=self.json_call("POST","/api/auth/logout",{},cookie,csrf)
        self.assertEqual(code,200)
        new_cookie,new_csrf,_=self.signin(username,"SchoolRevisionPassword2026")
        status,response,_=self.json_call("GET","/api/progress",cookie=new_cookie)
        self.assertEqual(status,200,response)
        self.assertEqual(json.loads(response)["lessons"][2]["submission_status"],"accepted")

    def test_bulk_student_accounts_are_atomic_and_role_protected(self):
        teacher_cookie,teacher_csrf,_=self.teacher()
        seed=uuid.uuid4().hex[:8]
        users=[
            {"username":"group."+seed+".1","display_name":"Учебный А","group_name":"А"},
            {"username":"group."+seed+".2","display_name":"Учебный Б","group_name":"А"},
        ]
        status,response,_=self.json_call(
            "POST","/api/students/bulk",{"students":users},teacher_cookie,teacher_csrf
        )
        self.assertEqual(status,201,response)
        items=json.loads(response)["accounts"]
        self.assertEqual(len(items),2)
        self.assertNotEqual(items[0]["temporary_password"],items[1]["temporary_password"])
        for user,record in zip(users,items):
            self.assertEqual(record["username"],user["username"])
            cookie,csrf,logged=self.signin(record["username"],record["temporary_password"])
            self.assertEqual(logged["role"],"student")
            status,_,_=self.json_call("POST","/api/students/bulk",
                  {"students":users},cookie,csrf)
            self.assertEqual(status,403)
        # One colliding username causes the entire group to be rolled back.
        bad=[users[0],{"username":"nope."+seed,"display_name":"Другой","group_name":"А"}]
        status,response,_=self.json_call("POST","/api/students/bulk",
                         {"students":bad},teacher_cookie,teacher_csrf)
        self.assertEqual(status,409,response)
        status,response,_=self.json_call("GET","/api/students",cookie=teacher_cookie)
        self.assertEqual(status,200,response)
        names=[row["username"] for row in json.loads(response)]
        self.assertNotIn("nope."+seed,names)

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
