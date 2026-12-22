"""Exercise the bundled game through the same buttons and exports used by players.

This is supplemental browser automation. Desktop launch, a real model and
independent hardware require separate evidence.
"""
import re
from collections import Counter

from gui_support import Client, expect, host, suite


def tutorial(c):
    c.photo("01-tutorial")
    coach = c.page.locator(".coach")
    for i in range(9):
        expect(coach.locator(".fraction b")).to_have_text(f"{i+1:02}")
        expect(c.button("完成本课", coach)).to_be_disabled()
        c.click("跳过本课", coach)
    expect(coach).to_contain_text("已达成 0 / 9")
    c.click("回顾课程")
    c.dialog.locator(".list-choice").first.click()
    c.click("世界")
    expect(c.page.locator(".district")).to_have_count(1)
    c.page.locator(".district").click()
    c.step_to(3)
    g = c.report("tutorial-transit")["Game"]
    assert g["Units"]["u1"]["Cargo"] == 50
    c.page.reload()
    c.startup()
    c.step_to(6)
    c.click("引导")
    c.click("完成本课", coach)
    expect(coach.locator("h1")).to_have_text("生产预设单位")
    c.click("上一步", coach)
    first = c.report("tutorial-first")["Game"]
    assert [first["Units"][k]["Bag"]["credit"] for k in ("h1", "u1")] == [81, 2]
    assert first["Me"]["Chip"] == 6
    c.step_to(13)
    g = c.report("tutorial-two")["Game"]
    assert [g["Units"][k]["Bag"]["credit"] for k in ("h1", "u1")] == [124, 2]
    assert g["Units"]["u1"]["Trips"] == 2
    c.photo("02-delivered")
    c.click("世界与存档")
    c.action("保存当前进度")
    c.dialog.get_by_text("选择复现点", exact=False).click()
    c.action(re.compile(r"^t13\s*·"), c.dialog)
    expect(c.dialog).to_have_count(0)
    v = c.report("tutorial-copy")["Game"]
    for key in ("Tick", "Units", "Events", "Me", "Cells", "Cards", "Rooms"):
        assert v[key] == g[key], key
    assert v["ID"] != g["ID"]
    print("Tutorial, cargo reload, 2 trips and checkpoint copy passed")


def mock(c):
    c.create("单房教程")
    c.debug()
    c.click(re.compile("^模型与用量"))
    c.click("真实模型")
    expect(c.button("授权连接并复试")).to_be_disabled()
    expect(c.dialog).to_contain_text("真实验收未执行")
    c.click("模拟模型")
    c.click("模拟生成、校验与装载")
    c.click("模拟生成")
    for fault in ("invalid", "denied", "timeout", "deep"):
        c.field("返回场景").select_option(fault)
        failed = c.action("用模拟数据生成", ok=False)
        assert not failed.get("Card") and not failed.get("Token")
    c.field("返回场景").select_option("")
    a = c.action("用模拟数据生成")
    b = c.action("用模拟数据生成")
    assert a["Card"] == b["Card"] and not a.get("Cached") and a["Token"] == 3
    assert b["Cached"] and not b.get("Token")
    expect(c.dialog).to_contain_text("模拟 · v2")
    c.photo("03-strategy")
    loaded = c.action(re.compile("^装载到"))
    assert loaded["Chip"] == 2
    reuse = c.action("用模拟数据生成")
    assert reuse["Cached"] and reuse["Card"] == a["Card"] and not reuse.get("Token")
    for amount in (25, 24):
        c.field("本地模拟 · 一个回运条件").fill(f"带回 {amount}")
        version = c.action("用模拟数据生成")
        assert version["Token"] == 3 and not version.get("Chip")
    c.field("本地模拟 · 一个回运条件").fill("带回 23")
    low = c.action("用模拟数据生成", ok=False)
    assert "不足" in low["Message"]
    c.close_dialog()
    c.step_to(7)
    g = c.report("mock-execution")["Game"]
    assert g["Units"]["h1"]["Bag"]["credit"] == 61
    assert g["Me"]["Chip"] == 4 and g["Me"]["Token"] == 1 and g["Me"]["Generated"] == 3
    assert sum(e["Action"] == "生成" and e["OK"] for e in g["Events"]) == 3
    assert sum(e["Action"] == "交付" and "30 credit" in e["Reason"] for e in g["Events"]) == 1
    assert a["Card"] in g["Units"]["u1"]["Cards"]
    # Full early-return path from GUI genesis, without changing cargo by hand.
    c.create("单房教程", source=12)
    c.click("策略")
    c.click("模拟生成")
    assert c.action("用模拟数据生成")["Token"] == 3
    assert c.action(re.compile("^装载到"))["Chip"] == 2
    c.close_dialog()
    c.step_to(7)
    early = c.report("mock-depleted")["Game"]
    assert early["Units"]["h1"]["Bag"]["credit"] == 43
    assert early["Units"]["u1"]["Trips"] == 1 and early["Me"]["Chip"] == 4 and early["Me"]["Token"] == 7
    assert sum(e["Action"] == "交付" and "12 credit" in e["Reason"] for e in early["Events"]) == 1
    print("Mock faults, cache, separate billing, threshold and early return passed")


def practice(c):
    c.create("独立练习")
    c.click("生产")
    c.switch("自选已生成的策略卡", True)
    expect(c.dialog.locator(".chips .selected")).to_have_count(2)
    expect(c.dialog).to_contain_text("采集、运输")
    assert c.action("生产采运机")["ID"] == "u1"
    c.close_dialog()
    c.step_to(14)
    before = c.report("practice-two")["Game"]
    assert before["Units"]["u1"]["Trips"] >= 2
    c.click("生产")
    c.field("出生位 · 相邻空格").select_option("5,6")
    assert c.action("生产采运机")["ID"] == "u2"
    c.close_dialog()
    assert c.report("practice-repeat")["Game"]["Me"]["Loaded"] == 4
    print("Separate practice, paid production, two trips and second unit passed")


def rules(c):
    c.create("单房教程")
    c.debug()
    c.click(re.compile("^策略与预设"))
    c.field("从已有版本复制").select_option("return")
    c.field("新名称").fill("短途运输")
    c.field("回运阈值").fill("20")
    assert "隔离试跑" in c.action("校验并试跑")["Message"]
    new = c.action("发布新版本")["Card"]
    assert c.action("装载新版本")["Chip"] == 2
    c.close_dialog()
    c.step_to(7)
    g = c.report("rules-edited")["Game"]
    assert g["Units"]["h1"]["Bag"]["credit"] == 51
    assert new in g["Units"]["u1"]["Cards"] and g["Me"]["Chip"] == 4
    c.debug()
    c.click(re.compile("^策略与预设"))
    c.field("从已有版本复制").select_option("return")
    c.action("装载所选版本")
    c.close_dialog()
    v = c.report("rules-reverted")["Game"]
    assert "return" in v["Units"]["u1"]["Cards"] and new not in v["Units"]["u1"]["Cards"]
    assert v["Me"]["Chip"] == 2 and v["Cards"][new]["Version"] == 2
    print("Trial, publish, upgrade and explicit rollback passed")


def checks(c):
    c.debug()
    c.click(re.compile("^图形化测试中心"))
    c.click("运行全部检查")
    expect(c.button("导出检查报告")).to_be_enabled()
    c.dialog.get_by_text("R02", exact=True).click()
    with c.page.expect_response("**/api/checks?id=R02"):
        c.click("复跑本项")
    c.photo("04-test-center")
    results = c.save_export("engine-checks", "导出检查报告")["Results"]
    assert [r["ID"] for r in results] == [f"R{i:02}" for i in range(1, 61)]
    count = Counter(r["Status"] for r in results)
    assert count == {"通过": 53, "受阻": 3, "未执行": 4}, count
    c.close_dialog()
    print("UI test center and single-case retry passed", count)


if __name__ == "__main__":
    with suite() as (browser, directory), host(directory) as (app, launcher):
        client = Client(browser, launcher.read_text()).startup()
        for case in (tutorial, mock, practice, rules, checks):
            case(client)
        client.end(app)
        client.finish()
