#!/usr/bin/env python3
"""Chromium end-to-end check of the actual Office Class UI and database."""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]

def wait_ready(url):
    for _ in range(150):
        try:
            with urllib.request.urlopen(url+"/api/health",timeout=1) as r:
                if r.status==200:return
        except Exception:time.sleep(.12)
    raise RuntimeError("The test server did not start")

def demo_workbook(path):
    with zipfile.ZipFile(path,"w") as archive:
        archive.writestr("mimetype","application/vnd.oasis.opendocument.spreadsheet")
        archive.writestr("content.xml","<office:document/>")

def main():
    chrome=shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:raise RuntimeError("Chrome/Chromium is required")
    with tempfile.TemporaryDirectory() as folder:
        tmp=Path(folder)
        port=free_port()
        url=f"http://127.0.0.1:{port}"
        env={**os.environ,
             "OFFICE_DEMO_MODE":"1","OFFICE_DATA_DIR":str(tmp/"db"),
             "OFFICE_HOST":"127.0.0.1","OFFICE_PORT":str(port),
             "OFFICE_SECURE_COOKIES":"0"}
        log=(tmp/"http.log").open("w")
        server=subprocess.Popen([sys.executable,str(ROOT/"server.py")],
             cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            wait_ready(url)
            sample=tmp/"work.ods"
            demo_workbook(sample)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,args=["--no-sandbox"])
                teacher=browser.new_context(viewport={"width":1280,"height":850})
                student=browser.new_context(viewport={"width":1100,"height":850})
                t=teacher.new_page()
                t.goto(url+"/login.html")
                t.locator("#username").fill("teacher-demo")
                t.locator("#password").fill("DemoTeacher2026!")
                t.locator("#submit").click()
                t.wait_for_url("**/teacher.html")
                t.locator("#newStudent").wait_for(state="visible")
                t.locator("#username").fill("e2e.student")
                t.locator("#display").fill("Ученик для проверки")
                t.locator("#group").fill("Тестовая")
                t.locator("#newStudent button[type=submit]").click()
                t.locator("#createdPassword").wait_for(state="visible")
                temporary=t.locator("#createdPassword").inner_text()
                assert temporary,len(temporary)
                s=student.new_page()
                s.goto(url+"/login.html")
                s.locator("#username").fill("e2e.student")
                s.locator("#password").fill(temporary)
                s.locator("#submit").click()
                s.wait_for_url("**/account.html")
                s.locator("#currentPassword").fill(temporary)
                s.locator("#newPassword").fill("NewStudentPasswordE2E2026!")
                s.locator("#confirmPassword").fill("NewStudentPasswordE2E2026!")
                s.locator("#passwordForm button[type=submit]").click()
                s.get_by_text("Пароль успешно изменён",exact=False).wait_for()
                print("Teacher/student account flow: OK",flush=True)

                # Every lesson starts from its original first slide and can reach the last.
                for lesson_id, count in enumerate([32,19,19,17,9,18,17,18,18,19,21,20,16], 1):
                    s.goto(url+f"/index.html#lesson={lesson_id}&tab=slides")
                    s.wait_for_function("document.querySelector('#slideImage')?.naturalWidth > 0")
                    assert s.locator("#slideImage").get_attribute("src").endswith("/001.png")
                    assert s.locator(".slide-toolbar [data-page='-1']").is_disabled()
                    assert s.locator("a[download][href^='pptx/']").get_attribute("href") == f"pptx/{lesson_id:02}.pptx"
                    s.locator(".slide-toolbar [data-page='1']").click()
                    s.wait_for_function("document.querySelector('#slideImage')?.complete && document.querySelector('#slideImage')?.naturalWidth > 0")
                    assert s.locator("#slideImage").get_attribute("src").endswith("/002.png")
                    s.locator("#slideThumbs summary").click()
                    s.locator(f"[data-page-to='{count}']").click()
                    s.wait_for_function("document.querySelector('#slideImage')?.complete && document.querySelector('#slideImage')?.naturalWidth > 0")
                    assert s.locator("#slideImage").get_attribute("src").endswith(f"/{count:03}.png")
                    assert s.locator(".slide-toolbar [data-page='1']").is_disabled()
                    assert s.locator("#slideError").is_hidden()
                print("All 13 presentations open and navigate without local export: OK",flush=True)

                s.goto(url+"/index.html#lesson=1&tab=slides")
                s.locator("#sidebarToggle").click()
                assert s.locator("#sidebarToggle").get_attribute("aria-expanded")=="false"
                s.locator("#brandHome").click()
                s.locator(".cover").wait_for(state="visible")
                print("Header, content toggle and home navigation: OK",flush=True)

                s.goto(url+"/index.html#lesson=1&tab=quiz")
                s.locator("[data-piece]").first.wait_for()
                from course_exercises import task_set,solution
                task=task_set(1)[0]
                for part in solution(task):
                    s.locator('[data-piece="'+str(part)+'"]').click()
                s.locator("[data-check]").click()
                s.get_by_text("✓ Верно!",exact=False).wait_for()
                assert s.locator("[data-check]").count()==0
                print("Immediate single-answer grading and lock: OK",flush=True)
                s.reload()
                s.locator(".trainer-shell").wait_for()
                # Persisted answer remains locked and can be reopened via the first dot.
                s.locator('[data-station="0"]').click()
                s.get_by_text("✓ Верно!",exact=False).wait_for()
                assert s.locator("[data-check]").count()==0
                s.goto(url+"/account.html")
                s.locator("#lessonsGrid").get_by_text("Тренажёр:",exact=False).first.wait_for()
                print("Checked answer survives reload and appears in progress: OK",flush=True)

                s.goto(url+"/index.html#lesson=1&tab=practice")
                s.locator("#submitWork").wait_for(state="visible")
                s.locator("#workFile").set_input_files(str(sample))
                s.locator("#submitWork button[type=submit]").click()
                s.get_by_text("Работа «work.ods» получена",exact=False).wait_for()
                t.goto(url+"/teacher.html")
                t.locator("[data-review]").first.wait_for()
                t.locator("[data-review]").first.click()
                t.locator("#reviewDialog").wait_for(state="visible")
                t.locator("#reviewStatus").select_option("revision")
                t.locator("#reviewComment").fill("Исправь формулу среднего значения.")
                t.locator("#saveReview").click()
                t.get_by_text("отправлена на доработку",exact=False).wait_for()
                s.goto(url+"/account.html")
                s.get_by_text("Исправь формулу среднего значения",exact=False).first.wait_for()
                print("Teacher feedback is visible to student: OK",flush=True)
                browser.close()
        finally:
            server.terminate()
            try:server.wait(timeout=5)
            except subprocess.TimeoutExpired:server.kill()
            log.close()
    print("ALL BROWSER END-TO-END CHECKS PASSED",flush=True)

if __name__=="__main__":
    main()
