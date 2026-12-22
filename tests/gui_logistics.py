"""Exercise the tutorial's logistics, observation, guard and autonomous production through the GUI."""
import re

from gui_support import Client, expect, host, suite
from gui_worlds import create_unit


def order(c, verb, *, target="", n=None, pos="", ok=True):
    c.click(verb, c.dialog)
    if target:
        c.field("目标").select_option(target)
    if pos:
        c.field("选择行动坐标").select_option(pos)
    if n is not None:
        c.field("明确请求数量").fill(str(n))
    return c.action("下令 · " + verb, ok=ok)


def depot(c):
    c.create("独立练习", initial=460)
    c.click("制造")
    for material in ["木材", "木材", "石材", "木板"]:
        c.click(material, c.dialog)
        c.action("执行配方 · " + material)
    c.close_dialog()
    create_unit(c, "credit 库", "7,5", fixed=True)
    create_unit(c, "工程机", "7,6")
    create_unit(c, "哨塔", "8,6", fixed=True)
    c.click("定位实体")
    c.click(re.compile("工程机"), c.dialog)
    c.click("调整指令")
    assert order(c, "交付", target="u1", n=8)["Cost"] == 1
    assert "不足" in order(c, "取货", target="u1", n=9, ok=False)["Message"]
    assert order(c, "取货", target="u1", n=4)["Cost"] == 1
    assert order(c, "交付", target="u3", n=4)["Cost"] == 1
    c.close_dialog()
    g = c.report("supply")["Game"]
    bank, worker, tower = [g["Units"][k] for k in ("u1", "u2", "u3")]
    shots = [e for e in g["Events"] if e["Actor"] == "u3" and e["Action"] == "攻击" and e["OK"]]
    assert [bank["Bag"]["credit"], worker["Bag"]["credit"]] == [4, 7]
    assert tower["Bag"]["credit"] == 20 + 4 - len(shots)
    assert len(shots) == 4 and all(e["Fee"] == 1 for e in shots)
    c.click("调整指令")
    order(c, "行进", pos="6,6")
    c.close_dialog()
    c.action("推进一步")
    c.click("调整指令")
    assert "相邻" in order(c, "取货", target="u1", n=1, ok=False)["Message"]
    c.close_dialog()
    after = c.report("depot-distance")["Game"]
    assert after["Units"]["u2"]["Bag"]["credit"] == 6
    assert after["Units"]["u1"]["Bag"]["credit"] == 4
    c.photo("12-coexist")
    print("Bank 0→8→4, carrier 18→7→6, tower supplied 4 and fired 4, distant withdrawal refused")


def factory(c):
    c.create("独立练习")
    c.click("生产")
    c.switch("自选已生成的策略卡", True)
    c.click("寻路 v1")
    c.field("出生位 · 相邻空格").select_option("5,6")
    assert c.action("生产采运机")["Chip"] == 6
    c.click("自动再生产")
    c.click("保留再生产 · v1")
    assert c.action(re.compile("^装载到"))["Chip"] == 2
    c.switch("自动保留余额再生产", True)
    c.close_dialog()
    c.advance(9)
    first = c.report("factory-blocked")["Game"]
    blocked = [e for e in first["Events"] if e["Actor"] == "h1" and not e["OK"]]
    assert len(blocked) == 1 and "出生格被占用" in blocked[0]["Reason"]
    assert first["Me"]["ChipSpent"] == 8 and "u2" not in first["Units"]
    c.advance(6)
    g = c.report("factory")["Game"]
    assert g["Me"]["Generated"] == 0 and g["Me"]["ChipSpent"] == 12
    assert g["Units"]["u1"]["Trips"] >= 1 and g["Units"]["u2"]["Home"] == "h1"
    assert g["Units"]["h1"]["Auto"] and "factory" in g["Units"]["h1"]["Cards"]
    print("Custom machine, installed reproduction policy, autonomous second machine, total chips 12")


def scout(c):
    c.create("独立练习", initial=600)
    assert create_unit(c, "全能机", "7,6")["Chip"] == 18
    c.action("原地待命")
    c.click("调整指令")
    assert order(c, "获取信息", pos="9,6")["Message"] == "credit = 100"
    assert "不可见" in order(c, "获取信息", pos="1,6", ok=False)["Message"]
    assert "脚下" in order(c, "采集", n=5, ok=False)["Message"]
    guard = order(c, "护卫")
    assert guard["Cost"] == 2
    order(c, "行进", pos="9,6")
    c.close_dialog()
    c.advance(2)
    c.click("调整指令")
    assert "不足" in order(c, "采集", n=101, ok=False)["Message"]
    assert order(c, "采集", n=50)["Cost"] == 1
    c.close_dialog()
    c.action("恢复自动")
    c.advance(9)
    g = c.report("scout")["Game"]
    scout = g["Units"]["u1"]
    assert scout["Trips"] >= 1 and scout["Maintained"] and scout["Intercept"]
    assert scout["Kills"] == 1 and g["Me"]["ChipSpent"] == 18
    assert all(op in scout["Cards"] for op in ("route", "gather", "return", "scan", "sight", "strike", "shield"))
    print("Scout used seven decisions, refused out-of-range read and excess collection, guarded, delivered and fought")


if __name__ == "__main__":
    with suite() as (browser, directory), host(directory) as (app, launcher):
        client = Client(browser, launcher.read_text()).startup()
        for case in (depot, factory, scout):
            case(client)
        client.end(app)
        client.finish()
