"""Isolated UI smoke test. No production server or account access."""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

import captia_monseo as m
from test_monseo import ROOT, TestEngine


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def body(self):
        assert self.headers["X-Captia-Token"] == "test"
        return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

    def do_GET(self):
        if self.path == "/api/state":
            return self.reply(200, {"token": "test"})
        if not m.route(
            self, self.path, self.command == "POST", None, ROOT, None, None, None
        ):
            self.send_error(404)

    do_POST = do_GET


def check_live(browser):
    base = "http://127.0.0.1:8766"
    page = browser.new_page()
    page.set_default_timeout(12000)
    page.route(
        "**/*",
        lambda route: (
            route.continue_()
            if route.request.method == "GET"
            and route.request.url.startswith(base + "/")
            else route.abort()
        ),
    )
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def links():
        page.goto(base + "/monseo", wait_until="domcontentloaded")
        page.wait_for_selector("#view h1")
        page.locator('[data-page="handoff"]').evaluate("b=>b.click()")

    links()
    row = (
        page.locator("#view .entry")
        .filter(has=page.locator('a[href^="/clipper-pro?"]'))
        .first
    )
    from urllib.parse import parse_qs, urlsplit

    for destination in ("lab", "studio", "clipper"):
        dest = row.locator(f'a[href^="/{destination}-pro?"]')
        identity = next(
            iter(parse_qs(urlsplit(dest.get_attribute("href")).query).values())
        )[0]
        dest.click()
        condition = (
            "id=>P.clips.some(c=>c.source===id)"
            if destination == "studio"
            else "id=>document.querySelector('#source')?.value===id"
        )
        page.wait_for_function(condition, arg=identity)
        print(destination, "selected")
        links()
    assert not errors, errors
    page.close()


def main():
    fixture = TestEngine()
    fixture.setUp()
    m._ENGINE = fixture.e
    try:
        with (
            ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server,
            sync_playwright() as p,
        ):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            installed = sorted(
                (Path(os.environ.get("LOCALAPPDATA", "~")) / "ms-playwright").glob(
                    "chromium-*/chrome-*/chrome.exe"
                )
            )
            browser = p.chromium.launch(
                executable_path=installed[-1] if installed else None
            )
            page = browser.new_page()
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{server.server_port}/monseo")
            page.wait_for_selector("#view h1")
            import sys
            if "--keyboard" in sys.argv:
                assert page.get_by_role("combobox",name="Perfil estratégico").count()==1
                tab = page.locator('[data-page="missions"]')
                group = tab.locator("xpath=..")
                if not group.evaluate("d=>d.open"):
                    group.locator("summary").press("Enter")
                tab.press("Enter")
                assert tab.get_attribute("aria-current")=="page"
                assert page.evaluate("document.activeElement.tagName")=="H1"
                page.keyboard.press("Tab")
                assert page.evaluate("document.activeElement.name")=="opportunity"
                goal=page.locator('select[name="goal"]')
                goal.press("End")
                assert goal.input_value()=="rank"
                with page.expect_response("**/api/monseo/mission") as response:
                    page.locator("#view form button").first.press("Enter")
                assert response.value.ok and len(fixture.tasks())==1
                change=page.get_by_role("button",name="Cambiar prioridad",exact=False)
                previous=change.inner_text()
                with page.expect_response("**/api/monseo/reprioritize") as response:
                    change.press("Enter")
                assert response.value.ok
                page.get_by_role("button",name=previous,exact=True).wait_for(state="detached")
                assert change.inner_text()!=previous
                assert not errors,errors
                print("Keyboard mission and priority OK")
                browser.close()
                server.shutdown()
                return
            tabs = page.locator("aside button")
            for i in range(tabs.count()):
                tabs.nth(i).evaluate("b=>b.click()")
            assert not errors, errors
            page.locator('[data-page="missions"]').evaluate("b=>b.click()")
            with page.expect_response("**/api/monseo/mission") as resp:
                page.locator("#view form button").first.click()
            assert resp.value.ok and len(fixture.tasks()) == 3
            print(tabs.count(), "views, mission created")
            mobile = browser.new_page(
                viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
            )
            mobile.on("pageerror", lambda e: errors.append(str(e)))
            mobile.goto(f"http://127.0.0.1:{server.server_port}/monseo")
            mobile.wait_for_selector("#view h1")
            buttons = mobile.locator("aside button")
            assert buttons.count() == tabs.count()
            for idx in range(buttons.count()):
                target = buttons.nth(idx)
                target.evaluate("b=>b.closest('details').open=true")
                target.tap()
                mobile.wait_for_function(
                    "title=>document.querySelector('#view h1').textContent===title",
                    arg=target.text_content(),
                )
                assert mobile.evaluate(
                    "document.documentElement.scrollWidth<=innerWidth"
                ), target.text_content()
            assert not errors, errors
            print(buttons.count(), "mobile views")
            mobile.close()
            import sys

            if "--live-readonly" in sys.argv:
                check_live(browser)
            browser.close()
            server.shutdown()
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()
