"""Exercise translations in the production UI. Never change a game through a test API."""
import re

from gui_support import Client, expect, host, suite


# Include collapsed explanations and screen-reader text. Raw DSL, protocol IDs,
# keys, file paths and the machine-readable portion of prompts are data.
STRINGS = """() => {
    const strings = new Set()
    const add = s => { if (s?.trim()) strings.add(s.trim()) }
    for (const el of document.querySelectorAll('body *:not(script, style, pre, code)')) {
        for (const ch of el.childNodes) if (ch.nodeType === 3) add(ch.nodeValue)
        for (const k of ['title','aria-label','placeholder','alt']) add(el.getAttribute(k))
        if (el.matches('textarea,input:not([type=password],[type=file])')) add(el.value)
    }
    return [...strings]
}"""
IDENTIFIERS = {
    "API", "Chat", "Completions", "DSL", "Esc", "GUI", "HTTP", "HTTPS", "JSON", "Ordiva", "SQLite",
    "IPv", "card", "dummy", "engine", "orbit", "signal", "tick", "time", "localhost", "IndexedDB",
}


def scan(page, locale, panel):
    expect(page.locator("html")).to_have_attribute("lang", locale)
    texts = page.evaluate(STRINGS)
    if locale == "en":
        texts.extend(page.locator(".rule-preview pre").all_text_contents())
    assert texts
    for text in texts:
        if locale == "en":
            assert not re.search(r"[\u3400-\u9fff。，；、（）]", text), (panel, text[:150])
        elif not text.startswith(("为 Ordiva", "https://")):
            words = re.findall(r"[a-zA-Z]{2,}", re.sub(r"https?://[0-9.:]+", "", text))
            unexpected = [w for w in words if w not in IDENTIFIERS and not re.fullmatch("[a-f]+", w)]
            assert not unexpected, (panel, unexpected[:3])


def toggle(c):
    c.page.locator(("dialog" if c.dialog.count() else ".bar") + " .language").click()


def both(c, panel):
    scan(c.page, "zh-CN", panel)
    toggle(c)
    scan(c.page, "en", panel)
    toggle(c)
    expect(c.page.locator("html")).to_have_attribute("lang", "zh-CN")


def tour(c):
    page = c.page
    both(c, "start")
    for i in range(10):
        page.locator(".steps button").nth(i).click()
        both(c, f"lesson {i + 1}")
        if i == 7:
            c.click("打开资源登记")
            expect(c.field("作用域")).to_have_value("stock")
            both(c, "new resource tutorial")
            c.close_dialog()
    page.locator(".steps button").first.click()
    c.step_to(6)
    both(c, "delivery")
    c.click("检查器")
    both(c, "inspector")
    c.click("图层")
    both(c, "layers")
    c.click("木材", page.locator(".layer-menu"))
    both(c, "wood layer")
    c.click("退出图层")
    c.click("世界")
    both(c, "world map")
    page.locator(".district").click()
    for button in ["定位实体", "世界与存档", "局域网联机", "设置与退出", "生产", "策略", "制造", "防御", "账本", "调整指令"]:
        if button == "策略":
            c.debug()
            c.close_dialog()
        if button == "调整指令":
            c.click("定位实体")
            c.click(re.compile("采运机"), c.dialog)
        c.click(button, page.locator(".dock") if button in ("生产", "策略", "制造", "防御") else None)
        expect(c.dialog).to_be_visible()
        both(c, button)
        if button == "局域网联机":
            c.click("前往加入")
            expect(c.dialog.get_by_role("alert")).to_contain_text("完整局域网地址")
            both(c, "address error")
            c.page.locator("input[type=url]").fill("http://127.0.0.1:32100")
            expect(c.dialog.get_by_role("alert")).to_have_count(0)
        if button == "设置与退出":
            c.click("全局变量", c.dialog)
            both(c, "globals")
        if button == "世界与存档":
            c.click("新建世界")
            for mode in ["单房教程", "独立练习", "正式世界", "多方推演", "隔离试验", "局域网"]:
                c.click(re.compile("^" + mode + r"\s"), c.dialog)
                if mode == "局域网":
                    c.switch("附加双人争格演练", True)
                both(c, "new " + mode)
        if button == "生产":
            c.click("固定设施", c.dialog)
            both(c, "structures")
        if button == "策略":
            preview = c.dialog.locator(".rule-preview")
            preview.locator("summary").click()
            c.switch("显示原始 JSON", True)
            original = preview.locator("pre").text_content()
            c.switch("显示原始 JSON", False)
            toggle(c)
            expect(preview).to_contain_text("Rule preview")
            assert not re.search(r"[一-鿿]", preview.locator("pre").text_content())
            c.switch("Show original JSON", True)
            expect(preview.locator("pre")).to_have_text(original)
            c.switch("Show original JSON", False)
            toggle(c)
            for pane in ["个人接口", "异地导入", "模拟生成"]:
                c.click(pane, c.dialog)
                both(c, pane)
        if button == "调整指令":
            for action in c.dialog.locator(".chips button:enabled").all():
                action.click()
                both(c, action.inner_text())
        # Close each panel without losing the selected actor.
        c.close_dialog()
    c.debug()
    both(c, "debug")
    for panel in ["图形化测试中心", "策略与预设", "变量与配方", "模型与用量", "事件与账本", "复现与存档"]:
        c.click(re.compile("^" + panel), c.dialog)
        if panel == "图形化测试中心":
            c.click("运行全部检查")
            expect(c.button("导出检查报告")).to_be_enabled()
            expect(c.dialog.locator(".ledger details")).to_have_count(60)
        if panel == "策略与预设":
            c.action("校验并试跑")
        both(c, panel)
        if panel == "变量与配方":
            c.click("登记配方")
            both(c, "recipe")
            c.click("检查与赋值")
            both(c, "variable permissions")
        c.close_dialog()
        c.debug()
    c.close_dialog()
    print("Bilingual tour passed all lessons, map, controls, world types, dialogs and 60 debug traces")


def playing_in_english(c):
    c.create("单房教程")
    c.click("设置与退出")
    c.field("界面语言").select_option("en")
    expect(c.dialog).to_have_accessible_name("Settings & exit")
    confirm = c.page.get_by_role("alertdialog")
    for action in ("Cancel", "Escape"):
        c.click("Save and stop host")
        expect(confirm).to_have_accessible_name(re.compile("Save and stop this host"))
        expect(c.button("Confirm", confirm)).to_be_visible()
        expect(c.button("Cancel", confirm)).to_be_focused()
        if action == "Escape":
            c.page.keyboard.press("Escape")
        else:
            c.click("Cancel", confirm)
        expect(confirm).to_have_count(0)
        expect(c.dialog).to_be_visible()
    c.click("Close")
    c.page.reload()
    c.startup()
    expect(c.page).to_have_title("Ordiva · Archipelago")
    expect(c.page.locator(".coach h1")).to_have_text("Make your first delivery")
    c.click("Skip lesson")
    expect(c.page.locator(".coach h1")).to_have_text("Build a preset")
    c.click("Previous lesson")
    c.click("Cards")
    c.click("External import")
    c.field("Strategy goal").fill("Keep 3 for movement")
    c.field("Decision card JSON").fill('{"bad":true}')
    prompt = c.field("Full generation prompt").input_value()
    assert "Allowed variables" in prompt and "Keep 3 for movement" in prompt
    assert not c.action("Validate and import", ok=False).get("Token")
    expect(c.dialog).to_contain_text("Provide one card JSON object")
    toggle(c)
    expect(c.field("策略目标")).to_have_value("Keep 3 for movement")
    expect(c.field("决策卡 JSON")).to_have_value('{"bad":true}')
    expect(c.field("完整生成提示词")).to_have_value(re.compile("为 Ordiva 生成"))
    expect(c.dialog).to_contain_text("单个 JSON 对象")
    toggle(c)
    c.click("Simulate")
    result = c.action("Generate with mock data")
    assert result["Token"] == 3
    expect(c.dialog).to_contain_text("Return with 30")
    assert c.action(re.compile("^Load onto #1 Hauler"))["Chip"] == 2
    c.click("Close")
    # Loading consumed the first step in the paused tutorial.
    expect(c.page.locator(".tick b")).to_have_text("0001")
    for _ in range(6):
        c.action("Step")
    expect(c.page.locator(".actor")).to_contain_text("1 trip")
    c.click("Ledger")
    c.field("Search ledger").fill("deliver")
    expect(c.dialog.locator(".ledger details").first).to_be_visible()
    expect(c.dialog).to_contain_text("Deliver 30 Credit")
    c.click("Close")
    c.click("Orders")
    c.click("Deliver", c.dialog)
    field = c.field("Resource or variable")
    field.select_option(label="Wood")
    expect(field).to_have_value("木材")
    toggle(c)
    expect(c.field("资源或变量")).to_have_value("木材")
    c.close_dialog()
    game = c.report("language-round-trip")["Game"]
    assert game["Tick"] == 7 and game["Units"]["u1"]["Trips"] == 1
    assert game["Me"]["Token"] == 7 and game["Me"]["Chip"] == 4
    print("English play, retained drafts, prompts, receipts, search and wire values passed")


def world_feedback(c):
    c.create("独立练习", initial=600)
    c.click("生产")
    c.click("固定设施", c.dialog)
    c.click(re.compile(r"^城墙\s*\d+ 耐久"), c.dialog)
    c.field("建筑位置 · 五格内").select_option("-3,-2")
    c.action("生产城墙", ok=False)
    both(c, "missing materials")
    c.close_dialog()
    c.click("制造")
    c.click("木材", c.dialog)
    c.action("执行配方 · 木材")
    both(c, "completed recipe")
    c.close_dialog()
    c.create("多方推演", seats=3, extra=True)
    c.debug()
    c.switch("全视觉", True)
    c.switch("全情报", True)
    c.field("暂停时推进步数").fill("95")
    c.action("推进")
    both(c, "bots, debug view")
    c.close_dialog()
    c.click("世界")
    both(c, "bots, world")
    c.page.locator(".district").last.click()
    for button in ("定位实体", "账本"):
        c.click(button)
        both(c, "bots " + button)
        c.close_dialog()
    c.create("隔离试验", scenario="root")
    c.debug()
    c.switch("全视觉", True)
    c.switch("全情报", True)
    c.action("发起同格投放")
    both(c, "T4 inspection")
    c.close_dialog()
    c.step_to(2)
    c.click("账本")
    both(c, "T4 ledger")
    c.close_dialog()
    c.create("局域网")
    c.click("局域网联机")
    c.dialog.get_by_text("只有一台电脑", exact=True).click()
    c.action("开启同机双端预检")
    both(c, "multiplayer host")
    c.action("结束联机会话")
    c.close_dialog()
    print("Bilingual world feedback, simulation, combat and LAN controls passed")


def unavailable_storage(browser, link):
    page = browser.new_page(locale="en-US")
    try:
        page.add_init_script("""Object.defineProperty(window, 'localStorage', {get() {throw new DOMException('denied')}})""")
        page.goto(link.split("#")[0])
        expect(page.get_by_text("Browser storage unavailable")).to_be_visible()
        page.locator(".language").click()
        expect(page.get_by_text("无法使用浏览器存储")).to_be_visible()
    finally:
        page.context.close()


def english_join(browser, url):
    c = Client(browser, url.split("#")[0], locale="en-US")
    try:
        expect(c.button("Join world")).to_be_visible()
        scan(c.page, "en", "join")
        c.field("Seat invitation code").fill("wrong-code")
        c.click("Join world")
        expect(c.page.locator(".warn")).to_contain_text("Host has not started")
        c.click("Switch to Chinese")
        expect(c.page.locator(".warn")).to_contain_text("主机尚未开启")
        expect(c.button("加入世界")).to_be_visible()
    finally:
        c.finish()
    print("Browser language detection, join screen and localized error passed")


if __name__ == "__main__":
    with suite() as (browser, directory), host(directory) as (app, launcher):
        unavailable_storage(browser, launcher.read_text())
        english_join(browser, launcher.read_text())
        client = Client(browser, launcher.read_text()).startup()
        try:
            tour(client)
            playing_in_english(client)
            world_feedback(client)
        finally:
            client.finish()
