"""Black-box acceptance helpers. Only use throwaway profiles and saves of this build."""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PROGRAM = Path(os.environ.get("ORDIVA_EXE", ROOT / "out/Ordiva")).resolve()
OUTPUT = Path(os.environ.get("ORDIVA_EVIDENCE", ROOT / "out/evidence")).resolve()
OUTPUT.mkdir(mode=0o700, parents=True, exist_ok=True)
expect.set_options(timeout=7500)


def cell_key(g, x, y):
    """Only the snapshot’s sparse cell dictionary uses array indices."""
    dx, dy = x - g["Min"]["X"], y - g["Min"]["Y"]
    assert 0 <= dx < g["Width"] and 0 <= dy < g["Height"]
    return str(dy * g["Width"] + dx)


def record(name, data):
    raw = json.dumps(data, ensure_ascii=False, indent=2)
    assert not any(secret in raw for secret in ('#host=', '"Codes":', 'Bearer ', 'http://', 'https://'))
    (OUTPUT / (name + ".json")).write_text(raw + "\n")


@contextlib.contextmanager
def host(directory):
    """Use the signed-in launcher's private handoff without echoing its URL."""
    app = subprocess.Popen([PROGRAM, "--headless", "--data", directory], stdout=subprocess.DEVNULL)
    launcher = Path(directory) / "launcher"
    try:
        for _ in range(500):
            assert app.poll() is None, "Host exited during startup"
            if launcher.exists() and launcher.stat().st_size:
                break
            time.sleep(0.02)
        else:
            raise RuntimeError("Local launcher did not become ready")
        yield app, launcher
    finally:
        if app.poll() is None:
            app.terminate()
        app.wait(timeout=10)


@contextlib.contextmanager
def suite():
    with tempfile.TemporaryDirectory(prefix="ordiva-e2e-") as saves, sync_playwright() as pw:
        executable = os.environ.get("CHROMIUM") or shutil.which("chromium")
        browser = pw.chromium.launch(executable_path=executable, args=["--disable-dev-shm-usage"])
        try:
            yield browser, saves
        finally:
            browser.close()


class Client:
    def __init__(self, browser, url, *, mobile=False, locale="zh-CN"):
        self.context = browser.new_context(
            locale=locale,
            viewport={"width": 390, "height": 844} if mobile else {"width": 1440, "height": 900},
            accept_downloads=True,
            reduced_motion="reduce",
        )
        self.page = self.context.new_page()
        self.page.set_default_timeout(7000)
        self.errors = []
        self.external = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)[:160]))
        self.page.on("request", lambda req: self.external.append(req.resource_type)
                     if req.url.startswith(("http:", "https:")) and not req.url.startswith(url.split("#")[0].rstrip("/") + "/") else None)
        try:
            self.page.goto(url)
        except Exception:
            raise AssertionError("Could not reach test Host") from None
        self.dialog = self.page.get_by_role("dialog")

    def startup(self):
        expect(self.page.locator(".bar")).to_be_visible()
        expect(self.page.locator(".map canvas")).to_be_visible()
        expect(self.page.locator(".map canvas")).to_have_attribute("data-ready", "true")
        return self

    def button(self, name, scope=None):
        return (scope or self.page).get_by_role("button", name=name, exact=isinstance(name, str))

    def click(self, label, scope=None):
        self.button(label, scope).click()

    def field(self, label):
        return self.page.get_by_label(label, exact=True).or_(
            self.page.locator("label.field").filter(has=self.page.get_by_text(label, exact=True))
            .locator("select, input, textarea")
        )

    def switch(self, name, value):
        sw = self.page.get_by_role("switch", name=name, exact=True)
        wanted = str(value).lower()
        if sw.get_attribute("aria-checked") != wanted:
            sw.click()
        expect(sw).to_have_attribute("aria-checked", wanted)

    def action(self, label, scope=None, *, ok=True):
        with self.page.expect_response("**/api/action") as response:
            self.click(label, scope)
        result = response.value.json()
        assert result.get("OK") == ok, (label, result.get("Message"))
        return result

    def close_dialog(self):
        self.click("关闭窗口")
        expect(self.dialog).to_have_count(0)

    def create(self, mode, *, scenario="", extra=False, seats=2, seed=731, initial=None,
               tick_ms=None, source=None, blank=False, crossing=False, name=""):
        self.click("世界与存档")
        self.click("新建世界")
        self.click(re.compile("^" + mode + r"\s"), self.dialog)
        if name:
            self.page.get_by_placeholder("留空自动命名").fill(name)
        if mode not in ("单房教程", "独立练习"):
            self.field("玩家人数").fill(str(seats))
            self.switch("首名玩家多管一间房", extra)
        self.field("地图种子").fill(str(seed))
        if scenario:
            self.field("隔离场景").select_option(scenario)
        if blank:
            self.switch("空白资源注册表", True)
        if crossing:
            self.switch("附加双人争格演练", True)
        if initial or tick_ms or source is not None:
            self.dialog.get_by_text("试验参数", exact=True).click()
            if initial:
                self.field("初始信用币（0 使用预设）").fill(str(initial))
            if source is not None:
                self.field("起始负熵点存量（0 使用预设）").fill(str(source))
            if tick_ms:
                self.field("每步毫秒").fill(str(tick_ms))
        btn = {"单房教程": "新建单房间演练", "独立练习": "新建独立练习"}.get(mode, "创建" + mode)
        self.action(btn, self.dialog)
        expect(self.dialog).to_have_count(0)
        expect(self.page.locator(".title-btn b")).to_have_text(mode)
        self.startup()

    def debug(self):
        self.click("调试中心")
        expect(self.dialog).to_have_accessible_name("调试中心")

    def advance(self, n):
        self.debug()
        self.field("暂停时推进步数").fill(str(n))
        self.action("推进", self.dialog)
        self.close_dialog()

    def step_to(self, tick):
        display = self.page.locator(".tick b")
        current = int(display.inner_text())
        assert current <= tick
        for step in range(current + 1, tick + 1):
            self.action("推进一步")
            expect(display).to_have_text(f"{step:04}")

    def photo(self, name):
        # Only capture defined gameplay views. Invitation and joining screens are excluded.
        assert not self.page.locator(".dlg-network").count()
        assert "#host=" not in self.page.url
        if self.button("关闭提示").count():
            self.click("关闭提示")
        # Wait for the next application repaint after a camera/scale change.
        self.page.wait_for_timeout(180)
        self.page.screenshot(path=OUTPUT / (name + ".png"), animations="disabled")

    def save_export(self, name, btn="导出记录"):
        with self.page.expect_download() as event:
            self.click(btn, self.dialog)
        data = json.loads(event.value.path().read_text())
        record(name, data)
        return data

    def report(self, name):
        self.click("账本")
        data = self.save_export(name)
        self.close_dialog()
        assert not data.get("Worlds") and not data.get("Model") and not data.get("Marks")
        return data

    def end(self, app):
        self.click("设置与退出")
        self.click("保存并退出主机")
        self.click("确认", self.page.get_by_role("alertdialog"))
        expect(self.page.get_by_text("世界已保存")).to_be_visible()
        assert app.wait(timeout=10) == 0

    def finish(self):
        self.context.close()
        assert not self.errors, self.errors
        assert not self.external, "unexpected non-game requests"
