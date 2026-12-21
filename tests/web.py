"""Play the static WebAssembly build without a Host or any API routes."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import threading

from gui_support import Client, ROOT, expect, suite


class Static(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


if __name__ == "__main__":
    handler = partial(Static, directory=str(ROOT / "out" / "web"))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, suite() as (browser, _):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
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
            other.close()
            for step in range(1, 7):
                client.click("推进一步")
                expect(page.locator(".tick b")).to_have_text(f"{step:04}")
            page.reload()
            client.startup()
            expect(page.locator(".tick b")).to_have_text("0006")
            report = client.report("wasm-restore")
            assert report["Game"]["Units"]["h1"]["Bag"]["credit"] == 81
            client.click("世界与存档")
            client.click("保存当前进度")
            expect(page.get_by_text("已写入本机存档")).to_be_visible()
            client.dialog.get_by_text("选择复现点", exact=False).click()
            client.dialog.get_by_text("t0 ", exact=False).first.click()
            expect(page.locator(".tick b")).to_have_text("0000")
            client.click("设置与退出")
            page.once("dialog", lambda prompt: prompt.accept())
            client.click("保存并退出 Host")
            expect(page.get_by_text("世界已保存")).to_be_visible()
            assert not any("/api/" in link for link in requests)
            print("Static WASM passed exclusive tab, delivery, IndexedDB reload, export, restore and quit")
        except Exception:
            print(client.errors, client.page.locator('body').inner_text()[:300])
            raise
        finally:
            server.shutdown()
            client.finish()
