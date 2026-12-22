"""GUI tests of production systems, permissions, initiatives and restart."""
import re

from gui_support import Client, cell_key, expect, host, suite


def price_limits(c):
    c.click("制造")
    c.dialog.get_by_text("估值试算 · 生产与回收", exact=True).click()
    details = c.dialog.locator("details").filter(has_text="理论单价")
    expect(details).to_contain_text("2 / 1")
    expect(details).to_contain_text("3 / 0")
    c.field("试算件数").fill("2")
    expect(details).to_contain_text("4 / 2")
    expect(details).to_contain_text("6 / 0")
    c.field("每次额外损耗").fill("0.01")
    c.field("理论单价").fill("10")
    expect(details).to_contain_text("21 / 19")
    expect(details).to_contain_text("22 / 18")
    c.close_dialog()
    print("Integer and fractional batch, split and salvage price preview passed")


def layers(c):
    for scene, quantities, expected in [
        ("layers", [(3, True)], [15, 2]), ("capacity", [(400, False), (300, False), (299, True)], [999, 101])
    ]:
        c.create("隔离试验", scenario=scene)
        c.click("图层")
        c.click("木材", c.page.locator(".layer-menu"))
        c.click("调整指令")
        c.click("交付", c.dialog)
        c.field("资源或变量").select_option("木材")
        for n, ok in quantities:
            c.field("明确请求数量").fill(str(n))
            v = c.action("下令 · 交付", ok=ok)
            if not ok:
                assert "只能再放 299" in v["Message"] and not v.get("Cost")
                if n == 400:
                    c.photo("05-rejected")
        c.close_dialog()
        c.click("世界")
        district = c.page.locator(".district").first
        expect(district).to_contain_text("木材 " + str(expected[0]))
        c.click("实体", c.page.locator(".layer-caption"))
        expect(district).to_contain_text("木材 " + str(expected[1]))
        district.click()
        c.click("地面", c.page.locator(".layer-caption"))
        if scene == "layers":
            c.photo("06-layers")
        g = c.report(scene)["Game"]
        u = next(e for e in g["Units"].values() if e["Name"] == "载货试验机")
        assert u["Bag"]["木材"] == expected[1] and u["Bag"]["credit"] == 49
        pos = cell_key(g, u["At"]["X"], u["At"]["Y"])
        assert g["Cells"][pos]["木材"] == expected[0]
        assert len([e for e in g["Events"] if e["Action"] == "交付"]) == len(quantities)
    print("Visible tiles, inventory layer, exact refusal and manual correction passed")


def registry(c):
    c.create("隔离试验", blank=True)
    c.click("图层")
    menu = c.page.locator(".layer-menu")
    expect(menu).not_to_contain_text("木材")
    c.click("图层")
    c.debug()
    c.click(re.compile("^变量与配方"))
    c.field("名称").fill("tick")
    c.field("用途").fill("试验")
    c.action("提交给 T4 注册", ok=False)
    c.field("名称").fill("木材")
    c.field("用途").fill("城墙原料")
    c.action("提交给 T4 注册")
    c.field("作用域").select_option("cell")
    c.field("名称").fill("雾深")
    c.field("用途").fill("测绘")
    c.field("默认值").fill("7")
    c.action("提交给 T4 注册")
    c.click("查看 雾深 图层")
    expect(menu).to_contain_text("雾深")
    c.click("雾深", menu)
    expect(menu).to_contain_text("木材")
    c.click("木材", menu)
    g = c.report("registered")["Game"]
    assert all(not v.get("木材", 0) and v["雾深"] == 7 for v in g["Cells"].values())
    assert not g["Units"]["h1"]["Bag"].get("木材")
    c.debug()
    c.click(re.compile("^变量与配方"))
    c.click("登记配方")
    c.field("配方名称").fill("制木")
    c.field("产物用途").fill("城墙原料")
    c.dialog.locator(".recipe-input").filter(has_text="木材").get_by_label("产出").fill("1")
    price = c.dialog.locator(".recipe-input").filter(has=c.page.get_by_text("信用币", exact=True)).get_by_label("投入")
    price.fill("10")
    c.action("校验并注册配方", ok=False)
    price.fill("11")
    c.action("校验并注册配方")
    c.click("前往实际制造")
    c.action("执行配方 · 制木")
    c.close_dialog()
    g = c.report("custom-craft")["Game"]
    assert g["Units"]["h1"]["Bag"]["木材"] == 1 and g["Units"]["h1"]["Bag"]["credit"] == 448
    c.debug()
    c.click(re.compile("^变量与配方"))
    c.click("检查与赋值")
    c.click("木材", c.dialog)
    c.action("收回权限")
    expect(c.button("木材", c.dialog)).to_have_count(0)
    c.close_dialog()
    expect(menu).not_to_contain_text("木材")
    g = c.report("revoked")["Game"]
    assert "木材" not in g["Defs"] and not g["Recipes"]
    assert all("木材" not in (u.get("Bag") or {}) for u in g["Units"].values())
    print("Blank registry, new layer, legal and illegal recipes, revoked stock passed")


def visibility(c):
    c.create("隔离试验", scenario="duel")
    c.debug()
    c.switch("隐藏底层时钟", True)
    for vision, intel in [(False, False), (True, False), (True, True), (False, True)]:
        c.switch("全视觉", vision)
        c.switch("全情报", intel)
        snap = c.save_export(f"observer-{int(vision)}{int(intel)}")
        g = snap["Game"]
        assert "Clock" not in g and "Tick" not in g and not snap.get("Marks")
        assert all("Tick" not in e for e in g["Events"])
        assert all("SpawnTick" not in e and "LastTick" not in e for e in g["Units"].values())
        assert (len(g["Cells"]) == g["Width"] * g["Height"]) == vision
        assert ("h2" in g["Units"]) == vision
        enemy = next(u for u in g["Units"].values() if u["Owner"] == "p2" and u["Level"] == "T2")
        assert bool(enemy.get("Bag")) == intel
    c.field("切换观察者").select_option("p2")
    expect(c.dialog).to_have_count(0)
    p2 = c.report("observer-p2")["Game"]
    assert p2["Me"]["ID"] == "p2" and not p2["View"]["Vision"] and not p2["View"]["Intel"]
    assert "h1" not in p2["Units"] and not p2.get("Tick")
    c.debug()
    c.switch("隐藏底层时钟", False)
    c.action("退出调试身份")
    expect(c.dialog).to_have_count(0)
    g = c.report("observer-closed")["Game"]
    assert g["Tick"] == 0 and g["Me"]["ID"] == "p1" and not g["View"]["Debug"]
    assert g["Clock"]["ID"]
    print("Independent visibility and intelligence, hidden time, switching and revocation passed")


if __name__ == "__main__":
    with suite() as (browser, directory), host(directory) as (app, launcher):
        client = Client(browser, launcher.read_text()).startup()
        for case in (price_limits, layers, registry, visibility):
            case(client)
        client.end(app)
        client.finish()
