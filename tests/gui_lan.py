"""Two distinct client profiles on ONE computer. Never certify R48-R50 with this."""
import os
import re

from gui_support import Client, expect, host, record, suite


def seat(host_ui):
    return host_ui.dialog.locator(".well.row").filter(has_text="p2")


def join(guest, code):
    guest.field("席位邀请码").fill(code)
    guest.click("加入世界")
    guest.startup()


def assert_redacted(report, seat_id):
    g = report["Game"]
    assert g["Me"]["ID"] == seat_id
    assert not g["View"]["Intel"] and not g["View"]["Vision"]
    assert not report.get("Model") and not report.get("Worlds") and not report.get("Marks")
    assert "Codes" not in report["Lobby"] and not report["Lobby"].get("Address")
    assert report["Session"] == report["Lobby"]["ID"]
    for unit in g["Units"].values():
        if unit["Owner"] != seat_id:
            assert not unit.get("Bag") and not unit.get("Cards") and not unit.get("VisibleInfo")
    for event in g["Events"]:
        if event["Owner"] != seat_id:
            assert not any(event.get(k) for k in ["Fee", "Token", "Chip", "TokenGrant", "ChipGrant", "Request", "Before", "After", "OtherBefore", "OtherAfter"])
    assert report["Range"]["ToTick"] == g["Tick"]


def run(browser, app, launcher):
    h = Client(browser, launcher.read_text()).startup()
    h.create("局域网", crossing=True, tick_ms=1000)
    h.click("局域网联机")
    with h.page.expect_response("**/api/interfaces") as response:
        h.click("刷新可用网卡")
    assert response.value.status == 200
    assert h.field("主机网卡").is_visible()
    private = os.environ.get("ORDIVA_PRIVATE_LAN") == "1"
    if private:
        h.action("开启局域网联机")
    else:
        h.dialog.get_by_text("只有一台电脑", exact=True).click()
        h.action("开启同机双端预检")
    # Never echo addresses or one-time invitations to test logs.
    url = h.dialog.locator("code.flex").inner_text()
    code = seat(h).locator("code").inner_text()
    guest = Client(browser, url)
    join(guest, code)
    expect(seat(h)).to_contain_text("已入席")
    h.click("重发", seat(h))
    confirm = h.page.get_by_role("alertdialog")
    expect(confirm).to_have_accessible_name("旧连接将失效，确认重发邀请码？")
    h.click("取消", confirm)
    expect(seat(h)).to_contain_text("已入席")
    assert not guest.button("调试中心").count()
    guest.click("局域网联机")
    expect(guest.dialog.locator("code")).to_have_count(1)
    guest.action("准备争格")
    expect(h.dialog).to_contain_text("待命 / 已准备")
    h.action("准备争格")
    for ui in (h, guest):
        expect(ui.dialog).to_contain_text("成功占位")
    before = []
    for ui, role in ((h, "p1"), (guest, "p2")):
        report = ui.save_export("lan-" + role + "-race")
        assert_redacted(report, role)
        before.append(report)
    a, b = before
    assert a["Session"] == b["Session"] and a["Game"]["ID"] == b["Game"]["ID"]
    assert a["Device"] != b["Device"]
    assert a["Lobby"]["LocalOnly"] == b["Lobby"]["LocalOnly"] == (not private)
    d = a["Game"]["Crossing"]
    assert b["Game"]["Crossing"] == d and d["Winner"] in ("p1", "p2")
    for r in (a, b):
        units = r["Game"]["Units"]
        assert sum(u["Level"] == "T2" and u["At"] == d["Target"] for u in units.values()) == 1
        assert any(e["Seq"] == d["Seq"] and e["Action"] == "争格裁定" for e in r["Game"]["Events"])
    print("Two clients saw a single occupancy and common event", d["Seq"])
    h.action("先锋机攻击对方")
    guest.action("先锋机攻击对方")
    for ui in (h, guest):
        ui.close_dialog()
    h.debug()
    for label in ("全视觉", "全情报"):
        expect(h.page.get_by_role("switch", name=label)).to_be_disabled()
    assert not guest.button("调试中心").count()
    h.close_dialog()
    guest.click("生产")
    original = b["Game"]["Units"]["h2"]["Bag"]["credit"]
    lost = []

    def interrupt(route):
        response = route.fetch()
        submitted = response.json()
        assert submitted.get("Queued"), submitted.get("Message")
        lost.append(submitted["Request"])
        # The Host has atomically persisted the order. Drop the reply.
        route.abort("failed")

    guest.page.route("**/api/action", interrupt, times=1)
    guest.click("生产采运机")
    expect(guest.button("核对并重试")).to_be_visible()
    assert len(lost) == 1
    guest.context.set_offline(True)
    guest.close_dialog()
    # The host keeps executing during the guest outage.
    current = int(h.page.locator(".tick b").inner_text())
    expect(h.page.locator(".tick b")).to_have_text(f"{current + 2:04}", timeout=7500)
    guest.context.set_offline(False)
    guest.page.reload()
    guest.startup()
    completed = guest.action("核对并重试")
    assert completed["Request"] == lost[0] and completed["ID"] == "u3" and not completed.get("Queued")
    expect(guest.button("核对并重试")).to_have_count(0)
    guest_report = guest.report("lan-p2-reconnected")
    host_report = h.report("lan-p1-after")
    assert_redacted(guest_report, "p2")
    assert_redacted(host_report, "p1")
    assert host_report["Session"] == guest_report["Session"] == a["Session"]
    assert guest_report["Device"] == b["Device"]
    assert not guest_report["Game"].get("Spec") and not guest_report["Game"]["View"]["Debug"]
    g = guest_report["Game"]
    actions = g["Events"]
    payments = [e for e in actions if e.get("Request") == "p2_" + lost[0]]
    assert len(payments) == 1, payments
    payment = payments[0]
    assert payment["Action"] == "生产" and payment["Target"] == "u3"
    assert payment["Before"]["credit"] == original and payment["After"]["credit"] == original - 69
    assert payment["Chip"] == 4 and payment["Fee"] == 1 and completed["Seq"] == payment["Seq"]
    assert g["Me"]["ChipSpent"] == 14 and g["Units"]["u3"]["Home"] == "h2"
    assert [e["State"] for e in guest_report["ClientActions"] if e.get("ID") == lost[0]] == [
        "发送", "回执中断", "重试", "已确认"
    ]
    shared = {e["Seq"] for e in actions if e["Action"] == "攻击"} & {
        e["Seq"] for e in host_report["Game"]["Events"] if e["Action"] == "攻击"
    }
    assert shared, "no mutually observed combat"
    print("Lost reply, reconnect, one payment and combat verified", sorted(shared))
    # Both seats now operate their own distinct T3 without changing roles.
    h.click("生产")
    assert h.action("生产采运机")["Queued"]
    h.close_dialog()
    first_tick = int(h.page.locator(".tick b").inner_text())
    h.page.wait_for_function("t => Number(document.querySelector('.tick b')?.textContent) >= t",
                             arg=first_tick + 8, timeout=14000)
    for ui, role, uid, hub in ((h, "p1", "u4", "h1"), (guest, "p2", "u3", "h2")):
        after = ui.report("lan-" + role + "-delivery")
        assert_redacted(after, role)
        assert after["Game"]["Units"][uid]["Trips"] >= 1
        assert any(e["Actor"] == uid and e["Target"] == hub and e["Action"] == "交付" and e["Fee"] == 1
                   for e in after["Game"]["Events"])
    print("Both seats produced and delivered independently")
    guest.click("局域网联机")
    guest.click("退出席位")
    expect(guest.field("席位邀请码")).to_be_visible()
    h.click("局域网联机")
    rotated = seat(h).locator("code").inner_text()
    assert rotated != code
    guest.field("席位邀请码").fill(code)
    guest.click("加入世界")
    expect(guest.page.get_by_text(re.compile("邀请码无效"))).to_be_visible()
    join(guest, rotated)
    expect(seat(h)).to_contain_text("已入席")
    confirm = guest.report("lan-p2-rejoined")
    assert confirm["Game"]["ID"] == g["ID"] and confirm["Game"]["Me"]["ChipSpent"] == 14
    h.action("结束联机会话")
    expect(guest.page.get_by_text(re.compile("主机已结束会话|会话已经结束"))).to_be_visible()
    h.close_dialog()
    assert not h.report("network-ended").get("Lobby")
    h.end(app)
    guest.finish()
    h.finish()
    record("lan-check", {
        "Environment": "同一台 Linux 云端机器，两个独立浏览器上下文，" + ("私有 IPv4" if private else "本机回环") + "，非跨设备验收",
        "Session": a["Session"], "World": g["ID"], "Rule": g["RuleVersion"], "DSL": g["DSLVersion"],
        "Seed": 731, "CrossingEvent": d["Seq"], "Winner": d["Winner"], "AttackEvents": sorted(shared),
        "ReplayedRequest": lost[0], "ProductionEvent": payment["Seq"],
        "LocalDebit": original - payment["After"]["credit"], "LoadCharge": payment["Chip"],
        "BothDelivered": True, "Rejoin": True, "OldInvitationRejected": True, "HostEnded": True, "PhysicalDevices": 1,
    })
    print("Leave, rejected invitation reuse, rejoin, Host end passed (one computer only)")


if __name__ == "__main__":
    with suite() as (browser, directory), host(directory) as (app, launcher):
        run(browser, app, launcher)
