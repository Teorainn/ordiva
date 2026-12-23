"""Play through the tutorial's advanced actions and persistent world transitions."""
import re

from gui_support import Client, cell_key, expect, host, suite


def create_unit(c, kind, tile, *, fixed=False, ok=True):
    c.click("生产")
    if fixed:
        c.click("固定设施")
    c.click(re.compile("^" + kind + r"\s*\d+ 耐久"), c.dialog)
    c.field("建筑位置 · 五格内" if fixed else "出生位 · 相邻空格").select_option(tile)
    result = c.action("生产" + kind, ok=ok)
    c.close_dialog()
    return result


def building(c):
    c.create("独立练习", initial=600)
    # No materials yet. A failed recipe must not debit the account.
    create_unit(c, "城墙", "-3,-2", fixed=True, ok=False)
    c.click("制造")
    for material in ["木材", "木材", "木材", "石材", "木板"]:
        c.click(material, c.dialog)
        assert c.action("执行配方 · " + material)["Cost"] == 1
    c.close_dialog()
    before = c.report("manufactured")["Game"]
    stock = before["Units"]["h1"]["Bag"]
    assert [stock[k] for k in ("木材", "木板", "石材", "credit")] == [1, 1, 1, 553]
    create_unit(c, "城墙", "-3,-2", fixed=True)
    create_unit(c, "信用币库", "-2,-1", fixed=True)
    create_unit(c, "哨塔", "0,-3", fixed=True)
    create_unit(c, "全能机", "-1,-2")
    c.click("定位实体")
    c.click(re.compile("全能机"), c.dialog)
    c.click("调整指令")
    c.click("破障", c.dialog)
    c.field("选择行动坐标").select_option("-3,-4")
    c.action("下令 · 破障")
    c.close_dialog()
    c.advance(12)
    c.photo("07-outpost")
    g = c.report("built")["Game"]
    assert [g["Units"][k]["Kind"] for k in ("u1", "u2", "u3", "u4")] == ["wall", "bank", "tower", "scout"]
    assert all(g["Units"][k]["Fixed"] for k in ("u1", "u2", "u3"))
    assert not g["Cells"][cell_key(g, -3, -4)].get("障碍耐久", 0)
    assert any(e["Action"] == "攻击" and e["Actor"] == "u3" and e["Fee"] == 1 for e in g["Events"])
    assert any(e["Action"] == "破障" and e["Actor"] == "u4" and e["Fee"] == 1 for e in g["Events"])
    c.click("定位实体")
    c.click(re.compile("城墙"), c.dialog)
    c.click("拆除城墙")
    confirm = c.page.get_by_role("alertdialog")
    c.click("取消", confirm)
    c.click("切换到英语")
    c.click("Dismantle wall")
    expect(confirm).to_contain_text("Materials and stored goods will be lost")
    c.click("Cancel", confirm)
    c.click("Switch to Chinese")
    c.click("拆除城墙")
    assert c.action("确认", confirm)["Cost"] == 1
    after = c.report("dismantled")["Game"]
    assert "u1" not in after["Units"]
    assert after["Units"]["h1"]["Bag"]["credit"] == g["Units"]["h1"]["Bag"]["credit"] - 1
    assert not after["Units"]["h1"]["Bag"].get("木材")
    print("Paid recipes, buildings, dismantling, scout, attack and obstacle removal passed")


def defenses(c):
    c.create("单房教程")
    c.click("防御", c.page.locator(".dock"))
    c.action("拦截投放 · 2 芯片")
    c.action("拦截投放")
    c.action("启动本体投放训练")
    c.close_dialog()
    c.advance(12)
    g = c.report("defended")["Game"]
    assert not g["Units"]["h1"]["Disabled"]
    assert any(e["Action"] == "拦截" and e["OK"] and e["Rule"] == "intercept" for e in g["Events"])
    c.click("防御", c.page.locator(".dock"))
    c.action("开放并撤防")
    c.action("启动本体投放训练")
    c.close_dialog()
    c.advance(12)
    marker = c.page.locator(".training-unit")
    expect(marker).to_have_accessible_name("投放训练机")
    marker.click()
    expect(c.page.locator(".inspector .machine-name")).to_contain_text("投放训练机")
    c.photo("tutorial-enemy-on-core")
    c.page.locator(".pin.core").click()
    expect(c.page.locator(".inspector .machine-name")).to_contain_text("T3")
    g = c.report("breached")["Game"]
    assert g["Units"]["h1"]["Disabled"] and g["Units"]["h1"]["Invader"]
    assert any(u["Owner"] == "training" and u["Level"] == "T2" and u["At"] == g["Units"]["h1"]["At"]
               for u in g["Units"].values())
    c.click("生产")
    expect(c.dialog).to_contain_text("失能后不能自行恢复")
    c.close_dialog()
    print("Same-room defense, removal, local takeover and production lock passed")


def root(c):
    c.create("隔离试验", scenario="root")
    c.debug()
    c.switch("全视觉", True)
    c.switch("全情报", True)
    c.action("发起同格投放")
    c.close_dialog()
    c.step_to(1)
    g = c.report("root-protected")["Game"]
    assert not g["Units"]["world"]["Disabled"]
    assert any(e["Action"] == "拦截" and e["Actor"] == "world" for e in g["Events"])
    assert g["Units"]["world"]["Bag"]["核心稳定度"] == 100
    c.debug()
    c.action("撤去中枢拦截")
    c.action("发起同格投放")
    c.close_dialog()
    c.step_to(2)
    v = c.report("root-inactive")["Game"]
    assert v["Units"]["world"]["Disabled"] and v["Units"]["world"]["Bag"]["核心稳定度"] == 0
    assert v["Units"]["world"]["Bag"]["credit"] == g["Units"]["world"]["Bag"]["credit"]
    assert v["Units"]["t1-world"]["Binding"] == "control/world"
    print("Isolated T4 local intervention changed stability, not money")


def bots(c):
    c.create("多方推演", seats=3, extra=True)
    c.debug()
    c.switch("全视觉", True)
    c.switch("全情报", True)
    c.field("暂停时推进步数").fill("95")
    c.action("推进")
    c.close_dialog()
    c.click("世界")
    expect(c.page.locator(".district")).to_have_count(4)
    c.photo("08-multiplayer")
    c.page.locator(".district").last.click()
    g = c.report("bots-p1")["Game"]
    assert g["Stats"]["攻击"] > 0 and g["Stats"]["生产"] >= 8
    assert len([r for r in g["Rooms"] if r["Mine"]]) == 2
    assert len({u["Owner"] for u in g["Units"].values() if u["Kind"] == "core"}) == 3
    c.debug()
    c.field("切换观察者").select_option("p2")
    expect(c.dialog).to_have_count(0)
    guest = c.report("bots-p2")["Game"]
    assert guest["ID"] == g["ID"] and guest["Tick"] == 95 and guest["Me"]["ID"] == "p2"
    assert guest["Me"]["ChipSpent"] > 4 and guest["Me"]["Loaded"] >= 3 and guest["Me"]["Bot"]
    assert len(guest["Cells"]) < len(g["Cells"])
    print("Bot combat and second viewpoint passed", g["Stats"])


def live(c):
    c.create("正式世界", extra=True, tick_ms=500)
    g = c.report("live-empty")["Game"]
    assert not g["Sandbox"] and not [u for u in g["Units"].values() if u["Level"] == "T2"]
    assert g["Units"]["h1"]["Bag"]["credit"] == 240 and g["Me"]["Loaded"] == 0
    c.click("生产")
    c.switch("自选已生成的策略卡", True)
    c.click("视觉 v1")
    expect(c.dialog).to_contain_text("装载 3 份策略")
    assert c.action("生产采运机")["Queued"]
    c.close_dialog()
    now = int(c.page.locator(".tick b").inner_text())
    # On a busy machine the browser may receive more than one elapsed tick per snapshot.
    c.page.wait_for_function("t => Number(document.querySelector('.tick b')?.textContent) >= t",
                             arg=now + 8, timeout=11000)
    g = c.report("live-trip")["Game"]
    assert g["Units"]["u1"]["Trips"] >= 1 and g["Me"]["ChipSpent"] == 6
    home = g["Units"]["h1"]["At"]
    assert create_unit(c, "工程机", f"{home['X']-1},{home['Y']}")["Queued"]
    expect(c.page.locator(".right-info")).to_contain_text("2 个单位")
    before = c.report("live-second")["Game"]
    assert before["Units"]["u2"]["Home"] == "h1" and before["Me"]["ChipSpent"] == 12
    return before


if __name__ == "__main__":
    with suite() as (browser, directory):
        with host(directory) as (app, launcher):
            client = Client(browser, launcher.read_text()).startup()
            for case in (building, defenses, root, bots):
                case(client)
            saved = live(client)
            client.end(app)
            client.finish()
        with host(directory) as (app, launcher):
            client = Client(browser, launcher.read_text()).startup()
            loaded = client.report("live-restored")["Game"]
            assert loaded["ID"] == saved["ID"] and loaded["Tick"] > saved["Tick"]
            assert loaded["Units"]["u2"]["Cards"] == saved["Units"]["u2"]["Cards"]
            assert loaded["Me"]["ChipSpent"] == saved["Me"]["ChipSpent"]
            client.end(app)
            client.finish()
            print("Formal world, custom build, production from earned credit and restart passed")
