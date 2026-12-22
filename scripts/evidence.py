"""Index the isolated QA runs and assemble the cloud-only evidence package."""
from __future__ import annotations

from collections import Counter
from html import escape
import json
import re

from package import archive, digest, OUT, ROOT, run, DIST

EVIDENCE = OUT / "verified"
REPORTS = """
after-reset before-reset bots-p1 bots-p2 breached built capacity co-located custom-craft defended
depot-distance factory-blocked factory lan-p1-after lan-p1-delivery lan-p1-race lan-p2-delivery
lan-p2-race lan-p2-reconnected lan-p2-rejoined layers live-empty live-restored live-second live-trip
manufactured mock-depleted mock-execution network-ended observer-00 observer-01 observer-10 observer-11
observer-closed observer-p2 original-after-reset practice-repeat practice-two registered revoked
root-inactive root-protected rules-edited rules-reverted scout supply tutorial-copy tutorial-first
tutorial-transit tutorial-two
""".split()
PICTURES = [
    ("tutorial", "单房教程"), ("delivered", "两轮交付"), ("strategy", "模拟回运卡"),
    ("test-center", "图形化测试中心"), ("rejected", "拒绝超量交付"), ("layers", "库存图层"),
    ("outpost", "建设与破障"), ("multiplayer", "多方推演"), ("mobile", "窄屏教程"),
    ("laptop", "笔记本布局"), ("mobile-production", "窄屏生产台"),
    ("coexist", "运输员与生产点"), ("layers-at-core", "三层实体共址"),
]
LOGS = """
go-tests race time-trials rebuild gui_lan gui_layout gui_logistics gui_map gui_smoke gui_systems gui_worlds
""".split()
RAW = ["engine-checks", "lan-check", "layout", "reference"]
GATES = {"R25", "R36", "R42", "R48", "R49", "R50", "R51"}


def load(stem):
    content = (EVIDENCE / f"{stem}.json").read_text()
    for marker in ("#host=", "http://", "https://", "Bearer ", '"Codes":', '"Key":', '"Endpoint":'):
        if marker in content:
            raise ValueError(f"Review redaction in {stem}")
    return json.loads(content)


def table_of_results():
    doc = (ROOT / "docs/ACCEPTANCE.md").read_text()
    rows = re.findall(r"^\| (R\d\d) \| (通过|失败|未执行|受阻) \| (.*) \|$", doc, re.MULTILINE)
    ids = [f"R{i:02}" for i in range(1, 61)]
    assert [r[0] for r in rows] == ids
    engine = load("engine-checks")
    assert [r["ID"] for r in engine["Results"]] == ids
    for row, item in zip(rows, engine["Results"]):
        assert row[0] == item["ID"]
        assert item["Seed"] == 731
        if row[0] not in GATES:
            assert row[1] == item["Status"] == "通过" and item["Trace"]
        else:
            assert item["Status"] in ("未执行", "受阻")
    assert "失败" not in (r[1] for r in rows)
    manual = doc[doc.index("## 手动桌面实测记录"):doc.index("## R01–R20")]
    return rows, engine, manual


def inspect_exports(engine):
    result = []
    for stem in REPORTS:
        report = load(stem)
        game = report["Game"]
        assert (game["RuleVersion"], game["DSLVersion"]) == (engine["Rules"], engine["DSL"])
        assert not any(report.get(k) for k in ("Worlds", "Marks", "Model"))
        assert not (report.get("Lobby") or {}).get("Address")
        assert game["Me"]["ID"] == game["View"]["Player"]
        if game.get("Spec"):
            assert game["Spec"]["Seed"] == 731
        if "Tick" not in game:
            assert all("Tick" not in e for e in game["Events"])
        result.append(dict(File=stem + ".json", World=game["ID"], Mode=game["Mode"],
                           View=game["View"], Tick=game.get("Tick"), Range=report["Range"],
                           LastSequence=max((e["Seq"] for e in game["Events"]), default=0)))
    ref = load("reference")
    for name in ("first", "two"):
        g = load(f"tutorial-{name}")["Game"]
        actual = [g["Units"][i]["Bag"]["credit"] for i in ("h1", "u1")] + [g["Me"]["Token"], g["Me"]["Chip"]]
        assert actual == ref["tutorial"]["first" if name == "first" else "second"]
    lan = load("lan-check")
    assert lan["PhysicalDevices"] == 1
    for player in ("p1", "p2"):
        report = load(f"lan-{player}-race")
        assert report["Lobby"]["LocalOnly"] and report["Session"] == lan["Session"]
        assert report["Game"]["ID"] == lan["World"]
        assert report["Game"]["Crossing"]["Seq"] == lan["CrossingEvent"]
    assert lan["BothDelivered"] and lan["HostEnded"] and lan["Rejoin"]
    return result, lan

def index(rows, engine, reports, lan):
    css = (ROOT / "scripts/doc.css").read_text()
    status = Counter(row[1] for row in rows)
    intro = "　".join(f"{k} {status[k]}" for k in ("通过", "失败", "未执行", "受阻"))
    output = [f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:">
<title>Ordiva · 验收证据</title><style>{css}
summary{{cursor:pointer; padding-block:.72rem}} details{{border-top:1px solid var(--rule)}}
.gallery{{display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(min(100%,285px),1fr))}}
.gallery img{{display:block;width:100%;height:220px;object-fit:contain;background:#0f1d29;border-radius:.5rem}}
summary b{{display:inline-block;min-width:4.6rem}}details ul{{font-size:.95rem}}
</style><body><header><div><b>Ordiva</b><span>验收证据 · 731</span></div></header>
<main><h1>验收未完成</h1><p>{intro}</p>
<p>Linux x86-64 · {engine['Rules']} / {engine['DSL']}。根据原始 60 项口径合并。下方可展开每项查看隔离引擎的实际输出，桌面实测笔记和其他证据分开保存。</p>
<nav><a href="验收报告.html">完整报告</a><a href="#pictures">13 张截图</a>
<a href="#cases">60 项复验</a><a href="#reports">50 份界面导出</a><a href="#logs">独立算例与日志</a></nav>
<p>真实模型未调用。双端预检来自一台机器，争格事件 #{lan['CrossingEvent']}，重试确认生产事件 #{lan['ProductionEvent']}。实际跨设备条件不足。</p>
<h2 id="pictures">界面记录</h2><div class="gallery">"""]
    for n, (name, label) in enumerate(PICTURES, 1):
        image = f"{n:02}-{name}.png"
        output.append(f'<a href="{image}"><img src="{image}" loading="lazy" alt="{label}">{n:02}　{label}</a>')
    output.append('</div><h2 id="cases">逐项复验</h2>')
    for (key, outcome, description), case in zip(rows, engine["Results"]):
        output.append(f'<details><summary><b>{key}</b><b>{outcome}</b>{escape(case["Title"])}</summary>')
        output.append(f'<p>{escape(description).replace(chr(96), "")}</p>')
        output.append(f'<p>引擎层 · {case["Status"]} · {escape(case["Detail"])}</p>')
        if case["Trace"]:
            output.append('<ul>' + ''.join(f'<li>{escape(line)}</li>' for line in case["Trace"]) + '</ul>')
        output.append('</details>')
    output.append('<h2 id="reports">各身份的实际导出</h2><table><tr><th>记录</th><th>身份</th><th>步数 / 最近可见事件</th></tr>')
    for report in reports:
        name = report["File"]
        tick = "受限" if report["Tick"] is None else str(report["Tick"])
        output.append(f'<tr><td><a href="{name}">{name}</a></td><td>{report["View"]["Player"]}</td>'
                      f'<td>{tick} / #{report["LastSequence"]}</td></tr>')
    output.append('</table><h2 id="logs">独立算例与日志</h2><ul>')
    for name in [n + ".txt" for n in LOGS] + [n + ".json" for n in RAW] + ["manual.md", "manifest.json"]:
        output.append(f'<li><a href="{name}">{name}</a></li>')
    return ("\n".join(output) + "</ul></main></body></html>").encode()


def main():
    rows, engine, manual = table_of_results()
    reports, lan = inspect_exports(engine)
    files = [f"{name}.json" for name in RAW + REPORTS]
    files += [f"{n:02}-{name}.png" for n, (name, _) in enumerate(PICTURES, 1)]
    files += [f"{key}.txt" for key in LOGS]
    contents = {n: (EVIDENCE / n).read_bytes() for n in files}
    for name, data in contents.items():
        assert data, name
        if name.endswith(".png"):
            assert data.startswith(b"\x89PNG\r\n\x1a\n")
        if name.endswith(".txt"):
            assert all(s not in data for s in (b"FAIL", b"Traceback", b"#host=", b"Bearer ", b"http://"))
    for name in (DIST, "Ordiva"):
        assert digest(OUT / name).encode() in contents["rebuild.txt"]
    contents["manual.md"] = manual.encode()
    contents["验收报告.html"] = (OUT / "验收报告.html").read_bytes()
    contents["index.html"] = index(rows, engine, reports, lan)
    manifest = {
        "Code": run("git", "rev-parse", "HEAD").strip(),
        "Seed": 731, "Rules": engine["Rules"], "DSL": engine["DSL"],
        "Platform": "Linux x86-64", "PhysicalDevices": 1, "LiveRequests": 0,
        "Overall": "未完成", "Combined": Counter(r[1] for r in rows),
        "Engine": Counter(i["Status"] for i in engine["Results"]),
        "Distribution": {n: digest(OUT / n) for n in ["Ordiva", DIST, "Ordiva-source.tar.gz"]},
        "Reports": reports,
        "Files": {n: digest(EVIDENCE / n) for n in files},
    }
    contents["manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
    for n in ("manual.md", "验收报告.html", "index.html", "manifest.json"):
        (EVIDENCE / n).write_bytes(contents[n])
    bundle = "Ordiva-evidence.tar.gz"
    archive(OUT / bundle, "Ordiva-evidence", contents)
    names = ["Ordiva", DIST, "Ordiva-source.tar.gz", bundle]
    (OUT / "SHA256SUMS").write_text("".join(f"{digest(OUT / n)}  {n}\n" for n in names))
    print(len(contents), "verified files", manifest["Combined"], manifest["Engine"])


if __name__ == "__main__":
    main()
