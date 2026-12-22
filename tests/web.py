"""Play the static WebAssembly build without a Host or any API routes."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import threading
import json
import re

from gui_provider import CARD, KEY, PASSWORD, MODEL, provider, enter, assert_private

from gui_support import Client, ROOT, expect, suite


class Static(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def web_cards(c):
    with provider() as service:
        enter(c)
        c.field("接口地址").fill(service.base)
        c.field("模型名称").fill(MODEL)
        c.field("API 密钥").fill(KEY)
        c.field("本机口令").fill(PASSWORD)
        c.click("加密保存并解锁")
        expect(c.dialog).to_contain_text("个人接口已解锁")
        c.field("策略目标").fill("Return with 30")
        c.click("生成并校验")
        expect(c.dialog).to_contain_text("玩家 API")
        c.click(re.compile("^装载到"))
        assert len(service.calls) == 1 and service.calls[0][:3] == ("/v1/chat/completions", True, True)
        c.close_dialog()
        c.click("策略")
        c.click("异地导入")
        c.field("决策卡 JSON").fill(json.dumps({**CARD, "Name": "Second haul"}))
        c.click("校验并导入")
        expect(c.dialog).to_contain_text("外部导入")
        c.close_dialog()
        assert len(service.calls) == 1
        assert set(c.external) == {"fetch"}
        c.external.clear()
        c.page.reload()
        c.startup()
        data = c.report("web-profiles")
        player = data["Game"]["Me"]
        assert [player[k] for k in ("Token", "Chip", "Generated", "Imported")] == [7, 4, 1, 1]
        secrets = [service.base, MODEL, KEY, PASSWORD]
        assert not any(s in json.dumps(data) for s in secrets)
        assert_private(c, secrets)
        print("WebAssembly reloaded both cards, with exactly one synthetic generation and one load")


def failed_wasm(browser, url):
    page = browser.new_page(locale="en-US")
    try:
        page.route("**/ordiva.wasm", lambda route: route.fulfill(body="invalid WebAssembly"))
        page.goto(url)
        expect(page.get_by_text("Cannot read ordiva.wasm")).to_be_visible()
        page.locator(".language").click()
        expect(page.get_by_text("无法读取 ordiva.wasm")).to_be_visible()
    finally:
        page.context.close()


if __name__ == "__main__":
    handler = partial(Static, directory=str(ROOT / "out" / "web"))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, suite() as (browser, _):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        failed_wasm(browser, url)
        client = Client(browser, url)
        try:
            page = client.page
            requests = []
            page.on("request", lambda req: requests.append(req.url))
            client.startup()
            expect(client.button("局域网联机")).to_have_count(0)
            other = client.context.new_page()
            other.goto(url)
            expect(other.get_by_text("已有标签页正在运行群岛", exact=False)).to_be_visible()
            other.locator(".language").click()
            expect(other.get_by_text("Ordiva is already running in another tab.", exact=False)).to_be_visible()
            other.locator(".language").click()
            other.close()
            for step in range(1, 7):
                client.click("推进一步")
                expect(page.locator(".tick b")).to_have_text(f"{step:04}")
            page.reload()
            client.startup()
            expect(page.locator(".tick b")).to_have_text("0006")
            report = client.report("wasm-restore")
            game = report["Game"]
            assert game["Units"]["h1"]["Bag"]["credit"] == 81
            assert game["RuleVersion"] == "orbit-3" and game["Side"] == 15
            assert game["Min"] == {"X": -7, "Y": -7}
            assert game["Rooms"][0]["Center"] == game["Clock"]["At"] == {"X": 0, "Y": 0}
            assert "ordiva.orbit-3" in page.evaluate("async () => (await indexedDB.databases()).map(x => x.name)")
            client.click("世界与存档")
            client.click("保存当前进度")
            expect(page.get_by_text("已写入本机存档")).to_be_visible()
            client.dialog.get_by_text("选择复现点", exact=False).click()
            client.dialog.get_by_text("t0 ", exact=False).first.click()
            expect(page.locator(".tick b")).to_have_text("0000")
            web_cards(client)
            client.click("设置与退出")
            client.click("保存并退出")
            client.click("确认", page.get_by_role("alertdialog"))
            expect(page.get_by_text("世界已保存")).to_be_visible()
            assert not any("/api/" in link for link in requests)
            print("Static WASM passed exclusive tab, delivery, IndexedDB reload, export, restore and quit")
        except Exception:
            print(client.errors, client.page.locator('body').inner_text()[:300])
            raise
        finally:
            server.shutdown()
            client.finish()
