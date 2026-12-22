"""Verify visible co-located entities and transitions between room, world and save scopes."""
import re

from gui_support import Client, expect, host, suite


def check_boundary_lines(c):
    # Measure the actual isometric drawing calls. The two axes intersect in
    # one tile. A stroke on either tile edge has a non-zero local midpoint.
    c.page.add_init_script("""{
        window.seams = new Map()
        const ctx = CanvasRenderingContext2D.prototype
        const start = ctx.moveTo, end = ctx.lineTo, stroke = ctx.stroke
        ctx.moveTo = function(x,y) { this.beginPoint = [x,y]; start.call(this,x,y) }
        ctx.lineTo = function(x,y) { this.endPoint = [x,y]; end.call(this,x,y) }
        ctx.stroke = function(...args) {
            const a=this.beginPoint,b=this.endPoint
            if(this.lineWidth===2.5 && a && b && Math.abs(b[0]-a[0])===48 && b[1]-a[1]===25) {
                const {e,f}=this.getTransform()
                window.seams.set([e,f,a[0]].join('/'),[e,f,a,b])
            }
            stroke.apply(this,args)
        }
    }""")
    c.page.reload()
    c.startup()
    c.page.wait_for_function("window.seams.size >= 32")
    lines = c.page.evaluate("Array.from(window.seams.values())")
    assert len(lines) == 32 and len({(x,y) for x,y,_,_ in lines}) == 31, len(lines)
    assert all(a[0]+b[0] == a[1]+b[1] == 0 for _,_,a,b in lines)
    print("16 × 16 · 32 half-step strokes cross 31 tile centres")


def reset_tutorial(c):
    c.step_to(3)
    original = c.report("before-reset")["Game"]
    c.action("重开演练并保留旧档")
    expect(c.page.locator(".tick b")).to_have_text("0000")
    c.page.reload()
    c.startup()
    c.click("世界")
    expect(c.page.locator(".district")).to_have_count(1)
    c.page.locator(".district").click()
    after = c.report("after-reset")["Game"]
    assert original["ID"] != after["ID"]
    assert after["Units"]["h1"]["At"] == original["Units"]["h1"]["At"]
    assert len(after["Rooms"]) == 1 and after["Width"] == after["Height"] == after["Side"] == 16
    assert after["Clock"]["At"] == {"X": 8, "Y": 8}
    assert sum(u["Level"] == "T3" for u in after["Units"].values()) == 1
    assert after["Me"]["Chip"] == 6 and after["Units"]["h1"]["Bag"]["credit"] == 31
    c.click("世界与存档")
    c.click(re.compile(original["ID"]), c.dialog)
    expect(c.page.locator(".tick b")).to_have_text("0003")
    loaded = c.report("original-after-reset")["Game"]
    assert loaded["Units"] == original["Units"] and loaded["Me"] == original["Me"]
    print("Tutorial reset created a new single room and preserved the previous cargo")


def inspect(c):
    c.create("隔离试验", scenario="breach", extra=True)
    c.debug()
    c.switch("全视觉", True)
    c.switch("全情报", True)
    c.close_dialog()
    c.click("防御", c.page.locator(".dock"))
    c.action("启动本体投放训练")
    c.close_dialog()
    c.step_to(1)
    c.page.locator(".pin.core").first.click()
    rail = c.page.locator(".inspector")
    for tier in ("T3", "T2", "T1"):
        c.click(re.compile("^" + tier + r"\s*·"), rail)
        expect(rail.locator(".machine-name")).to_contain_text(tier)
        expect(rail).to_contain_text("实体变量与已装卡")
    expect(rail).to_contain_text("control/h1")
    g = c.report("co-located")["Game"]
    core = g["Units"]["h1"]["At"]
    assert {u["Level"] for u in g["Units"].values() if u["At"] == core} == {"T1", "T2", "T3"}
    c.photo("13-layers-at-core")
    c.click("图层")
    c.click("障碍耐久", c.page.locator(".layer-menu"))
    c.click("世界")
    districts = c.page.locator(".district")
    expect(districts).to_have_count(3)
    districts.last.click()
    expect(rail).to_contain_text("3 号生产点")
    expect(c.page.locator("button.layer")).to_contain_text("障碍耐久")
    c.click("退出图层")
    c.click("定位实体")
    c.click(re.compile("1 号生产点"), c.dialog)
    expect(rail).to_contain_text("1 号生产点")
    c.page.mouse.move(1, 1)
    canvas = c.page.locator(".map canvas")
    canvas.focus()
    canvas.press("ArrowLeft")
    canvas.press("Enter")
    expect(rail.locator(".machine-name")).to_have_count(0)
    expect(rail).to_contain_text("地面变量")
    for _ in range(core["X"] - 1):
        canvas.press("ArrowLeft")
    canvas.press("Enter")
    expect(rail).to_contain_text("T2 边界 · T4 直属")
    for _ in range(5):
        canvas.press("ArrowRight")
    for _ in range(core["Y"] - 4):
        canvas.press("ArrowUp")
    canvas.press("Enter")
    rock = rail.locator(".value-tile").filter(has_text="障碍耐久")
    expect(rock.locator("span").last).to_have_text("4")
    rock.click()
    expect(c.page.locator("button.layer")).to_contain_text("障碍耐久")
    c.click("退出图层")
    c.click("查看时间引用与全局变量")
    expect(c.dialog).to_contain_text("engine/time@t4")
    c.click(re.compile("引用位置"), c.dialog)
    c.click("T1 · 时钟", rail)
    expect(c.dialog).to_contain_text("engine/time@t4")
    c.close_dialog()
    assert g["Units"]["h1"]["Disabled"] and not g["Units"]["h3"]["Disabled"]
    print("Co-located T1/T2/T3, empty floor, rock, overlay, second room and clock reference passed")


if __name__ == "__main__":
    with suite() as (browser, directory), host(directory) as (app, launcher):
        client = Client(browser, launcher.read_text()).startup()
        check_boundary_lines(client)
        reset_tutorial(client)
        inspect(client)
        client.end(app)
        client.finish()
