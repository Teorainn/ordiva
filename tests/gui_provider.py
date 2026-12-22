"""Run actual browser-side requests only against an ephemeral, synthetic CORS fixture."""
import contextlib
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from gui_lan import seat, join
from gui_support import Client, expect, host, suite

KEY = "fixture-only-not-a-credential"
PASSWORD = "temporary test passphrase"
MODEL = "fixture-model-v7"
GOAL = "private-generation-instruction"
CARD = dict(Family="return", Name="Relay", Desc="Deliver 30", Amount=30,
            When={"Op": "ge", "Field": "cargo", "N": 30})


@contextlib.contextmanager
def provider():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def headers_for(self, status):
            self.send_response(status)
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Content-Type", "application/json")
            if status == 307:
                self.send_header("Location", "/unexpected-redirect")
            self.end_headers()

        def do_OPTIONS(self):
            self.headers_for(204)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.calls.append((self.path, self.headers.get("Authorization") == "Bearer "+KEY,
                                      self.headers.get("Cookie") is None and self.headers.get("Referer") is None, body))
            self.headers_for(self.server.status)
            data = {"choices": [{"message": {"content": self.server.content}}]}
            self.wfile.write(json.dumps(data).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.base = "http://127.0.0.1:" + str(server.server_port)
        server.status = 200
        server.content = json.dumps(CARD)
        server.calls = []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def assert_private(c, secrets):
    assert c.page.evaluate("""secrets => [localStorage,sessionStorage].every(
      store => Object.values(store).every(v => secrets.every(s => !v.includes(s))))""", secrets)
    assert all(s not in c.page.locator("body").inner_text() for s in (KEY, PASSWORD))


def enter(c):
    c.click("策略")
    c.field("装载对象").select_option("u1")
    c.click("个人接口")


def flow(c, service, directory):
    secrets = [KEY, PASSWORD, MODEL, GOAL, service.base]
    game = urlsplit(c.page.url).netloc
    unsafe, unexpected, submissions = [], [], []

    def monitor(req):
        if urlsplit(req.url).netloc == game:
            if any(s in req.url or s in (req.post_data or "") for s in secrets):
                unsafe.append(req.resource_type)
            if req.url.endswith("/api/action"):
                submissions.append(req.post_data_json["Cmd"]["Op"])
        elif req.url.startswith(("http:", "https:")) and req.url != service.base+"/v1/chat/completions":
            unexpected.append(req.resource_type)

    c.page.on("request", monitor)
    enter(c)
    c.field("模型名称").fill(MODEL)
    c.field("API 密钥").fill(KEY)
    c.field("本机口令").fill(PASSWORD)
    for uri in ("http://example.invalid", service.base+"/v1?key=bad", c.page.url.split("#")[0]):
        c.field("接口地址").fill(uri)
        c.click("加密保存并解锁")
        expect(c.dialog.get_by_role("alert")).to_contain_text("HTTPS")
    assert not service.calls
    c.field("接口地址").fill(service.base + "/v1/")
    c.click("加密保存并解锁")
    expect(c.dialog).to_contain_text("个人接口已解锁")
    assert_private(c, secrets)
    with c.page.expect_download() as dl:
        c.click("导出加密配置")
    encrypted = dl.value.path().read_text()
    assert set(json.loads(encrypted)) == {"version", "salt", "iv", "body"}
    assert not any(s in encrypted for s in secrets)
    c.page.reload()
    c.startup()
    enter(c)
    expect(c.dialog).to_contain_text("解锁个人接口")
    c.field("本机口令").fill("incorrect temporary passphrase")
    c.click("解锁接口")
    expect(c.dialog.get_by_role("alert")).to_contain_text("口令错误")
    assert not service.calls
    c.field("本机口令").fill(PASSWORD)
    c.click("解锁接口")
    expect(c.dialog).to_contain_text("个人接口已解锁")
    c.field("策略目标").fill(GOAL)
    c.dialog.locator("summary").filter(has_text="完整生成提示词").click()
    prompt = c.field("完整生成提示词").input_value()
    assert all(v in prompt for v in ("cargo","balance","available","tick","Family","When","Args","8192",GOAL))
    assert not any(s in prompt for s in (KEY,PASSWORD,MODEL,service.base,"p1","p2"))
    for status, content, error in [(401,KEY,"拒绝访问"),(429,KEY,"请求过多"),
                                   (307,"","未取得有效"),(200,"bad","未取得有效"),
                                   (200,json.dumps({**CARD,"Name":KEY}),"未取得有效")]:
        service.status,service.content = status,content
        c.click("生成并校验")
        expect(c.dialog.get_by_role("alert")).to_contain_text(error)
        assert not submissions
        assert_private(c, secrets)
    service.content = json.dumps({**CARD,"Do":"write"})
    assert not c.action("生成并校验",ok=False).get("Token")
    service.content = json.dumps(CARD)
    result = c.action("生成并校验")
    assert result["Token"] == 3 and not result.get("Chip") and not result.get("Cost")
    expect(c.dialog).to_contain_text("玩家 API")
    assert c.action(re.compile("^装载到"))["Chip"] == 2
    assert len(service.calls) == 7
    for path, authorized, private, body in service.calls:
        assert path == "/v1/chat/completions" and authorized and private
        assert body == {"model":MODEL,"stream":False,"messages":[{"role":"user","content":prompt}]}
    c.close_dialog()
    c.step_to(7)
    report = c.report("personal-api")
    g = report["Game"]
    assert g["Me"]["Token"] == 7 and g["Me"]["Chip"] == 4 and g["Me"]["Generated"] == 1
    assert g["Units"]["u1"]["Trips"] == 1 and g["Units"]["h1"]["Bag"]["credit"] == 61
    assert all(s not in json.dumps(report) for s in secrets)
    enter(c)
    c.click("删除个人接口")
    c.click("取消", c.page.get_by_role("alertdialog"))
    expect(c.button("导出加密配置")).to_be_visible()
    c.click("删除个人接口")
    c.click("确认", c.page.get_by_role("alertdialog"))
    c.field("恢复加密配置").set_input_files({"name":"vault.json","mimeType":"application/json","buffer":encrypted.encode()})
    c.field("本机口令").fill(PASSWORD)
    c.click("解锁接口")
    expect(c.dialog).to_contain_text("个人接口已解锁")
    c.click("锁定")
    c.close_dialog()
    assert_private(c, secrets)
    print("Local CORS fixture, encrypted profile, refusal, restore, single generation and load passed")
    c.create("单房教程")
    c.click("策略")
    c.click("异地导入")
    assert c.field("完整生成提示词").input_value()
    before = len(submissions)
    for value in ({"api_key":KEY}, {**CARD, "When":{"key":KEY}}, {"password":PASSWORD}):
        c.field("决策卡 JSON").fill(json.dumps(value))
        c.click("校验并导入")
        expect(c.dialog.get_by_role("alert")).to_contain_text("不要包含凭据")
        assert len(submissions) == before and not unsafe
    c.field("决策卡 JSON").fill(json.dumps({**CARD,"Family":"issue"}))
    assert not c.action("校验并导入",ok=False).get("Token")
    c.field("决策卡 JSON").fill(json.dumps(CARD).replace('"Amount": 30','"Amount": 20, "Amount": 30'))
    assert not c.action("校验并导入",ok=False).get("Chip")
    c.field("读取卡片文件").set_input_files({"name":"card.json","mimeType":"application/json","buffer":json.dumps(CARD).encode()})
    expect(c.field("决策卡 JSON")).to_have_value(json.dumps(CARD))
    result = c.action("校验并导入")
    assert result["Card"] and not any(result.get(k) for k in ["Cost","Chip","Token"])
    expect(c.dialog).to_contain_text("外部导入")
    assert c.action(re.compile("^装载到"))["Chip"] == 2
    c.close_dialog()
    c.step_to(7)
    g = c.report("external-card")["Game"]
    assert len(service.calls) == 7
    assert g["Units"]["h1"]["Bag"]["credit"] == 61
    assert [g["Me"][k] for k in ("Generated","Imported","Token","Chip")] == [0,1,10,4]
    assert not any(e["Action"]=="生成" for e in g["Events"])
    assert not unsafe and not unexpected
    assert set(c.external)=={"fetch"}
    c.external.clear()
    assert_private(c, secrets)
    for path in Path(directory).glob("*.sqlite*"):
        assert all(s.encode() not in path.read_bytes() for s in secrets)
    print("External JSON, duplicate/permission rejection, no fake generation, Chip only, no secrets at Host passed")

    # Revise an imported card twice via the same browser. Registration only
    # debits Token and does not hot-swap a running card. A fresh load costs Chip.
    imported = result["Card"]
    selected = imported
    before = len(service.calls)
    enter(c)
    c.field("模型名称").fill(MODEL)
    c.field("API 密钥").fill(KEY)
    c.field("本机口令").fill(PASSWORD)
    c.field("接口地址").fill(service.base)
    c.click("加密保存并解锁")
    for amount in (24, 22, 20):
        expect(c.dialog).to_contain_text("个人接口已解锁")
        c.field("新建或修改").select_option(selected)
        c.field("策略目标").fill(f"Return with {amount}")
        previous = 30 if selected == imported else amount + 2
        service.content = json.dumps({**CARD, "Amount": amount, "When": {**CARD["When"], "N": amount}})
        revision = c.action("生成并校验")
        sent = service.calls[-1][3]["messages"][0]["content"]
        assert "待修改的条件与数量" in sent and f'"Amount":{previous},' in sent
        assert f"Return with {amount}" in sent
        assert revision["Token"] == 3 and not revision.get("Chip") and not revision.get("Cost")
        selected = revision["Card"]
        c.click("个人接口")
        c.field("本机口令").fill(PASSWORD)
        c.click("解锁接口")
    expect(c.dialog).to_contain_text("词元不足，未请求模型")
    expect(c.button("生成并校验")).to_be_disabled()
    assert len(service.calls) == before + 3
    c.close_dialog()
    g = c.report("card-revisions")["Game"]
    assert g["Cards"][imported]["Amount"] == 30 and g["Cards"][selected]["Amount"] == 20
    assert g["Cards"][selected]["Version"] == g["Cards"][imported]["Version"] + 3
    assert imported in g["Units"]["u1"]["Cards"] and selected not in g["Units"]["u1"]["Cards"]
    assert [g["Me"][k] for k in ("Token","Chip","Generated","Imported")] == [1,4,3,1]
    c.click("策略")
    c.click("异地导入")
    c.field("新建或修改").select_option(selected)
    assert '"Amount":20,' in c.field("完整生成提示词").input_value()
    c.field("决策卡 JSON").fill(json.dumps({**CARD, "Name": "Restored"}))
    again = c.action("校验并导入")
    assert not again.get("Token") and not again.get("Chip")
    assert c.action(re.compile("^装载到"))["Chip"] == 2
    c.close_dialog()
    g = c.report("card-reloaded")["Game"]
    assert [g["Me"][k] for k in ("Token","Chip","Generated","Imported")] == [1,2,3,2]
    assert again["Card"] in g["Units"]["u1"]["Cards"] and imported not in g["Units"]["u1"]["Cards"]
    assert len(service.calls) == before + 3 and not unsafe
    assert_private(c, secrets)
    assert c.external == ["fetch"] * 3
    c.external.clear()
    print("API revisions, unchanged live binding, low Token and explicit Chip-only reload passed")



def guest_api(browser, h, service):
    h.create("局域网")
    h.click("局域网联机")
    h.dialog.get_by_text("只有一台电脑", exact=True).click()
    h.action("开启同机双端预检")
    guest = Client(browser, h.dialog.locator("code.flex").inner_text())
    join(guest, seat(h).locator("code").inner_text())
    h.close_dialog()
    guest.click("策略")
    guest.field("装载对象").select_option("h2")
    guest.click("个人接口")
    guest.field("模型名称").fill(MODEL)
    guest.field("API 密钥").fill(KEY)
    guest.field("本机口令").fill(PASSWORD)
    guest.field("接口地址").fill(service.base + "/v1/chat/completions")
    guest.click("加密保存并解锁")
    expect(guest.dialog).to_contain_text("个人接口已解锁")
    service.content = json.dumps(dict(Family="factory",Name="Reserve",Desc="Keep 40",Amount=40,
                                      When={"Op":"ge","Field":"balance","N":120}))
    before = len(service.calls)
    reg = guest.action("生成并校验")
    assert reg["Token"] == 3 and reg["Card"].startswith("p2/factory/")
    assert len(service.calls) == before + 1 and service.calls[-1][1:3] == (True,True)
    assert guest.action(re.compile("^装载到"))["Queued"]
    guest.close_dialog()
    guest.page.wait_for_function("t => Number(document.querySelector('.tick b')?.textContent) >= t",
                                 arg=int(guest.page.locator(".tick b").inner_text())+2)
    other = h.report("provider-host")["Game"]
    own = guest.report("provider-guest")["Game"]
    assert reg["Card"] in own["Units"]["h2"]["Cards"] and reg["Card"] not in other["Cards"]
    assert other["Me"]["TokenSpent"] == other["Me"]["ChipSpent"] == 0
    assert own["Me"]["TokenSpent"] == 3 and own["Me"]["ChipSpent"] == 2
    assert all(s not in json.dumps([other,own]) for s in (PASSWORD,MODEL,KEY,service.base))
    assert_private(guest,[PASSWORD,MODEL,KEY,service.base])
    assert guest.external == ["fetch"]
    guest.external.clear()
    h.click("局域网联机")
    h.action("结束联机会话")
    h.close_dialog()
    guest.finish()
    print("An independent non-Host seat generated and loaded a T3 card, private balances passed")


def without_secure_storage(browser, link, service):
    # Simulate a browser that cannot protect a key locally. Card drafting
    # and import must remain available without exposing the credential fields.
    c = Client(browser, link).startup()
    c.page.add_init_script("Object.defineProperty(window.crypto, 'subtle', {value: undefined})")
    try:
        c.page.reload()
        c.startup()
        enter(c)
        expect(c.dialog).to_contain_text("请勿在明文局域网页面输入密钥")
        expect(c.field("API 密钥")).to_have_count(0)
        c.click("切换到英语", c.dialog)
        expect(c.dialog).to_contain_text("Never enter a key over plain HTTP on a LAN")
        c.click("External import")
        c.field("Decision card JSON").fill(json.dumps(CARD))
        receipt = c.action("Validate and import")
        assert receipt["Card"] and not receipt.get("Token") and not receipt.get("Chip")
        assert not service.calls and not c.external
        print("No credential entry without Web Crypto, external prompt and import available")
    finally:
        c.finish()


def restart(browser, directory, service):
    with host(directory) as (app, launcher):
        previous = launcher.read_text()
        client = Client(browser, previous).startup()
        enter(client)
        client.field("接口地址").fill(service.base)
        client.field("模型名称").fill(MODEL)
        client.field("API 密钥").fill(KEY)
        client.field("本机口令").fill(PASSWORD)
        client.click("加密保存并解锁")
        expect(client.dialog).to_contain_text("个人接口已解锁")
        client.close_dialog()
        client.end(app)
        client.click("切换到英语")
        client.page.goto("about:blank")  # fresh document, same browser storage
    with host(directory) as (app, launcher):
        link = launcher.read_text()
        assert link != previous, "launch secret must rotate"
        assert urlsplit(link).netloc == urlsplit(previous).netloc, "default origin changed on restart"
        client.page.goto(link)
        client.startup()
        client.click("Cards")
        client.click("Personal API")
        expect(client.dialog).to_contain_text("Unlock personal API")
        client.field("Local passphrase").fill(PASSWORD)
        client.click("Unlock API")
        expect(client.dialog).to_contain_text("Personal API unlocked")
        assert_private(client, [KEY, PASSWORD, MODEL, service.base])
        client.click("Close")
        client.click("Switch to Chinese")
        client.end(app)
        client.finish()
    print("Restart kept browser origin, language and locked profile, launcher secret rotated")


if __name__ == "__main__":
    with suite() as (browser, directory), host(directory) as (app, launcher), provider() as stub:
        without_secure_storage(browser, launcher.read_text(), stub)
    with suite() as (browser, directory), provider() as stub:
        restart(browser, directory, stub)
        assert not stub.calls
    with suite() as (browser,directory), host(directory) as (app,launcher), provider() as stub:
        client = Client(browser,launcher.read_text()).startup()
        flow(client,stub,directory)
        guest_api(browser,client,stub)
        client.end(app)
        client.finish()
