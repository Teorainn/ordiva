"""Verify the map, keyboard selection, dialogs and compact navigation on real layouts."""
from gui_support import Client, expect, host, record, suite


def measure(c, selector):
    return c.page.locator(selector).evaluate("""el => ({
        width: el.clientWidth, overflow: Math.max(0,el.scrollWidth-el.clientWidth),
        height: el.clientHeight, viewport: [innerWidth,innerHeight]
    })""")


def layout(c):
    records = {}
    for width, height in [(1440, 900), (1280, 720), (1024, 768), (768, 1024),
                          (390, 844), (360, 740)]:
        c.page.set_viewport_size({"width": width, "height": height})
        c.page.wait_for_timeout(200)
        c.click("引导")
        c.page.locator(".rail-scroll").evaluate("el => el.scrollTop = 0")
        c.page.mouse.move(width - 1, 1)
        if width == 390:
            c.photo("09-mobile")
        if width == 1280:
            c.photo("10-laptop")
        observations = {s: measure(c, s) for s in (".bar", ".rail-scroll", ".dock", ".shell")}
        for btn in ("生产", "策略", "制造", "防御", "账本"):
            c.click(btn, c.page.locator(".dock") if btn != "账本" else None)
            expect(c.dialog).to_be_visible()
            observations[btn] = measure(c, ".dialog-scroll")
            if width == 360 and btn == "生产":
                c.photo("11-mobile-production")
            c.page.keyboard.press("Escape")
            expect(c.dialog).to_have_count(0)
        if width <= 820:
            c.click("打开菜单")
            c.click("调试中心")
            expect(c.dialog).to_have_accessible_name("调试中心")
            observations["调试中心"] = measure(c, ".dialog-scroll")
            c.close_dialog()
        for btn in ("放大地图", "缩小地图", "复位视角", "图层"):
            c.click(btn)
        c.click("信用币", c.page.locator(".layer-menu"))
        c.click("实体", c.page.locator(".layer-caption"))
        c.click("退出图层")
        c.click("世界")
        expect(c.page.locator(".district")).to_have_count(1)
        c.page.keyboard.press("Escape")
        expect(c.page.locator(".district")).to_have_count(0)
        records[str(width)] = observations
        print(width, "overflow", {k: v["overflow"] for k,v in observations.items() if v["overflow"]})
    record("layout", records)
    assert all(v["overflow"] <= 1 for sizes in records.values() for v in sizes.values())


def english_layout(c):
    c.click("切换到英语")
    page = c.page
    for width, height in [(1440, 900), (1280, 720), (1024, 768), (820, 900), (768, 1024),
                          (580, 820), (420, 877), (390, 844), (360, 740)]:
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(150)
        for name in (".bar", ".rail-scroll", ".dock", ".shell", ".map-tools", ".map"):
            assert measure(c, name)["overflow"] <= 1, (width, name)
        if width in (360, 1280):
            c.photo("english-" + str(width))
        for btn in ("Production", "Cards", "Craft", "Defense", "Ledger", "Orders"):
            c.click(btn, page.locator(".dock") if btn not in ("Ledger", "Orders") else None)
            expect(c.dialog).to_be_visible()
            clipped = c.dialog.evaluate("""el => [...el.querySelectorAll(
                '.dialog-scroll,.dialog-head,.pair,button,.row,.stack,.well,select,.list-choice,.cols,.seg'
                )].filter(e => e.clientWidth > 0 && e.scrollWidth > e.clientWidth + 2)
                .map(e => [e.className || e.tagName, e.innerText.slice(0,24), e.scrollWidth-e.clientWidth])""")
            assert not clipped, (width, btn, clipped)
            page.keyboard.press("Escape")
            expect(c.dialog).to_have_count(0)
    c.click("Switch to Chinese")
    print("English UI and six dialogs fit nine widths from 360 to 1440")


def controls(c):
    c.page.set_viewport_size({"width": 1280, "height": 800})
    start = c.report("layout-spawn")["Game"]["Units"]["u1"]["At"]
    canvas = c.page.locator(".map canvas")
    canvas.focus()
    canvas.press("ArrowLeft")
    canvas.press("Enter")
    expect(c.page.locator(".inspector")).to_contain_text("1 号生产点")
    c.click("生产")
    c.click("地图选格")
    expect(c.page.locator(".picking")).to_be_visible()
    canvas.focus()
    canvas.press("ArrowRight")
    canvas.press("Enter")
    expect(c.dialog).to_be_visible()
    expect(c.field("出生位 · 相邻空格")).to_have_value(f"{start['X']},{start['Y']}")
    c.close_dialog()
    c.page.locator(".pin.core").click()
    expect(c.page.locator(".inspector")).to_contain_text("已装卡")
    c.page.locator(".inspector details details summary").first.click()
    expect(c.page.locator(".inspector")).to_contain_text("触发条件")
    c.click("隐藏名称")
    box = canvas.bounding_box()
    x, y = box["width"] / 2, box["y"] + 0.5 * box["height"]
    c.page.mouse.move(x, y)
    c.page.mouse.down()
    c.page.mouse.move(x + 70, y + 60, steps=8)
    c.page.mouse.up()
    c.page.mouse.wheel(0, -200)
    c.click("显示名称")
    c.click("复位视角")
    c.click("引导")
    c.action("运行默认策略")
    expect(c.button("暂停演练").first).to_be_visible()
    c.action("暂停演练", c.page.locator(".timebar"))
    print("Keyboard, map picker, pan, zoom, cards and guide controls passed")


if __name__ == "__main__":
    with suite() as (browser, directory), host(directory) as (app, launcher):
        client = Client(browser, launcher.read_text()).startup()
        layout(client)
        english_layout(client)
        controls(client)
        client.end(app)
        client.finish()
