"""Verify visible co-located entities and transitions between room, world and save scopes."""
import re

from gui_support import Client, cell_key, expect, host, suite


def check_room_grid(c):
    # Each ground tile clips exactly one patch of texture. Measure the actual
    # projection from the canvas transform, independent of the UI labels.
    c.page.add_init_script("""{
        window.tiles = []
        const ctx = CanvasRenderingContext2D.prototype
        const clip = ctx.clip, clear = ctx.clearRect
        ctx.clearRect = function(...args) {
            if (this === window.ground) window.tiles = []
            clear.apply(this,args)
        }
        ctx.clip = function(...args) {
            if (this !== window.ground) {
                window.ground = this
                window.tiles = []
            }
            const {e,f}=this.getTransform()
            window.tiles.push([e/devicePixelRatio,f/devicePixelRatio])
            clip.apply(this,args)
        }
    }""")
    c.page.reload()
    c.startup()
    c.page.wait_for_function("() => window.tiles.length >= 225")
    tiles = c.page.evaluate("window.tiles")
    assert len(tiles) == len(set(map(tuple, tiles))) == 225
    top, bottom = min(tiles, key=lambda p: p[1]), max(tiles, key=lambda p: p[1])
    left, right = min(tiles), max(tiles)
    cx, cy = (top[0] + bottom[0]) / 2, (top[1] + bottom[1]) / 2
    sx, sy = (right[0] - left[0]) / 28, (bottom[1] - top[1]) / 28
    lattice = set()
    for x, y in tiles:
        dx, dy = (x - cx) / sx, (y - cy) / sy
        lattice.add((round((dx + dy) / 2), round((dy - dx) / 2)))
    assert lattice == {(x, y) for x in range(-7, 8) for y in range(-7, 8)}
    canvas = c.page.locator(".map canvas")
    coords = c.page.locator(".tile-coordinates .coords")
    c.click("隐藏名称")
    for x, y in [(-7, -7), (7, 7), (-7, 7), (7, -7), (0, 0)]:
        canvas.click(position={"x": cx + (x - y) * sx, "y": cy + (x + y) * sy})
        expect(coords).to_have_text([f"({x}, {y})"] * 2)
    expect(c.page.locator(".inspector")).to_contain_text("房间中心")
    c.click("切换到英语")
    expect(c.page.locator(".tile-coordinates")).to_contain_text("Local (0, 0)")
    expect(c.page.locator(".tile-coordinates")).to_contain_text("World (0, 0)")
    expect(c.page.locator(".inspector")).to_contain_text("Room center")
    c.click("Switch to Chinese")
    c.click("显示名称")
    c.click("引导")
    print("Rendered 225 distinct diamonds and selected all four room corners and the T4 origin")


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
    assert len(after["Rooms"]) == 1 and after["Width"] == after["Height"] == after["Side"] == 15
    assert after["Clock"]["At"] == after["Rooms"][0]["Center"] == {"X": 0, "Y": 0}
    assert after["Min"] == {"X": -7, "Y": -7}
    assert after["RuleVersion"] == "orbit-3"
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
    expect(rail).to_contain_text("训练方")
    c.click("切换到英语")
    expect(rail).to_contain_text("Training team")
    expect(rail.locator(".tile-coordinates")).to_contain_text("Local (-2, -2)")
    expect(rail.locator(".tile-coordinates")).to_contain_text("World (-17, -2)")
    c.click("Switch to Chinese")
    g = c.report("co-located")["Game"]
    core = g["Units"]["h1"]["At"]
    assert {u["Level"] for u in g["Units"].values() if u["At"] == core} == {"T1", "T2", "T3"}
    c.photo("13-layers-at-core")
    c.click("图层")
    c.click("障碍耐久", c.page.locator(".layer-menu"))
    c.click("世界")
    districts = c.page.locator(".district")
    expect(districts).to_have_count(3)
    c.page.wait_for_function("() => window.tiles.length === 675")
    expect(districts.locator(".district-center")).to_have_text(["世界 (-15, 0)", "世界 (0, 0)", "世界 (15, 0)"])
    c.photo("room-centers")
    districts.last.click()
    c.page.wait_for_function("() => window.tiles.length === 225")
    expect(rail).to_contain_text("3 号生产点")
    t3 = g["Units"]["h3"]["At"]
    expect(rail.locator(".tile-coordinates .coords")).to_have_text([
        f"({t3['X']-15}, {t3['Y']})", f"({t3['X']}, {t3['Y']})"])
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
    # Room 01 spans world X -22…-8. Going past -7 locally stays at the last tile.
    for _ in range(8):
        canvas.press("ArrowLeft")
    canvas.press("Enter")
    coords = rail.locator(".tile-coordinates .coords")
    expect(coords).to_have_text(["(-7, -2)", "(-22, -2)"])
    for _ in range(4):
        canvas.press("ArrowRight")
    for _ in range(2):
        canvas.press("ArrowUp")
    canvas.press("Enter")
    expect(coords).to_have_text(["(-3, -4)", "(-18, -4)"])
    rock = rail.locator(".value-tile").filter(has_text="障碍耐久")
    strength = g["Cells"][cell_key(g, -18, -4)]["障碍耐久"]
    assert 2 <= strength <= 4
    expect(rock.locator("span").last).to_have_text(str(strength))
    c.photo("room-local-world")
    rock.click()
    expect(c.page.locator("button.layer")).to_contain_text("障碍耐久")
    c.click("退出图层")
    c.click("查看时间引用与全局变量")
    expect(c.dialog).to_contain_text("engine/time@t4")
    c.click(re.compile("引用位置"), c.dialog)
    expect(coords).to_have_text(["(0, 0)", "(0, 0)"])
    c.click("T1 · 时钟", rail)
    expect(c.dialog).to_contain_text("engine/time@t4")
    c.close_dialog()
    assert g["Units"]["h1"]["Disabled"] and not g["Units"]["h3"]["Disabled"]
    print("Co-located T1/T2/T3, empty floor, rock, overlay, second room and clock reference passed")


def cross_room(c):
    c.create("隔离试验", seats=3, scenario="duel")
    coords = c.page.locator(".tile-coordinates .coords")
    expect(coords).to_have_text(["(7, 0)", "(-8, 0)"])
    start = c.report("cross-start")["Game"]
    actor = next(u for u in start["Units"].values() if u["Level"] == "T2" and u["Owner"] == "p1")
    for tick, x, local in [(1, -7, -7), (2, -8, 7)]:
        c.click("调整指令")
        c.click("行进", c.dialog)
        target = c.field("选择行动坐标")
        target.select_option(f"{x},0")
        expect(target.locator("option:checked")).to_have_text(f"局部 ({local}, 0) · 世界 ({x}, 0)")
        c.action("下令 · 行进")
        c.close_dialog()
        c.step_to(tick)
        expect(coords).to_have_text([f"({local}, 0)", f"({x}, 0)"])
        game = c.report(f"cross-step-{tick}")["Game"]
        unit = game["Units"][actor["ID"]]
        assert unit["At"] == {"X": x, "Y": 0} and unit["Home"] == actor["Home"]
        assert unit["Bag"]["credit"] == actor["Bag"]["credit"] - tick
        moves = [e for e in game["Events"] if e["Action"] == "移动" and e["Actor"] == actor["ID"]]
        assert len(moves) == tick and moves[-1]["At"] == unit["At"] and moves[-1]["Fee"] == 1
    c.page.reload()
    c.startup()
    expect(coords).to_have_text(["(7, 0)", "(-8, 0)"])
    print("Traversed a negative world coordinate room edge in both directions, paid exactly two steps and reloaded")


def largest_world(c):
    # Check the entire drawn footprint, not only the room count in the snapshot.
    c.create("隔离试验", seats=6, extra=True)
    c.click("世界")
    expect(c.page.locator(".district")).to_have_count(9)
    c.page.wait_for_function("() => window.tiles.length === 45*45")
    for width, height in [(1440, 900), (1024, 768), (768, 1024), (480, 800), (390, 844), (360, 740)]:
        c.page.set_viewport_size({"width": width, "height": height})
        for language in ["zh-CN","en"]:
            if language == "en":
                c.click("切换到英语")
            expect(c.page.locator("html")).to_have_attribute("lang", language)
            c.page.wait_for_function("""() => {
                const area = document.querySelector('.map canvas').getBoundingClientRect()
                if (window.tiles.length !== 45*45) return false
                const xs = window.tiles.map(([x])=>x), ys = window.tiles.map(([,y])=>y)
                const xmin=Math.min(...xs), xmax=Math.max(...xs), ymin=Math.min(...ys), ymax=Math.max(...ys)
                const dx=(xmax-xmin)/88, dy=(ymax-ymin)/88
                if (Math.abs(xmin+xmax-area.width)>2 || xmin-dx<0 || xmax+dx>area.width ||
                    ymin-dy<0 || ymax+dy>area.height) return false
                const labels = Array.from(document.querySelectorAll('.district'),el => el.getBoundingClientRect())
                return labels.every((a,i) => labels.every((b,j) =>
                    i===j || a.right<=b.left || b.right<=a.left || a.bottom<=b.top || b.bottom<=a.top))
            }""")
            if language == "en":
                c.click("Switch to Chinese")
    c.photo("nine-mobile")
    c.page.locator(".district").first.click()
    expect(c.page.locator(".tile-coordinates .coords")).to_have_text(["(-2, -2)", "(-17, -17)"])
    c.page.set_viewport_size({"width": 1440, "height": 900})
    print("Nine rooms, 2,025 tiles and separated bilingual labels at six widths passed")


if __name__ == "__main__":
    with suite() as (browser, directory), host(directory) as (app, launcher):
        client = Client(browser, launcher.read_text()).startup()
        check_room_grid(client)
        reset_tutorial(client)
        inspect(client)
        cross_room(client)
        largest_world(client)
        client.end(app)
        client.finish()
