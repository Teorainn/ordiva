"""Build the offline player archive from an explicit allowlist."""
from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import time
import zipfile

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"
DESKTOP = {
    "linux": ("Ordiva", "Ordiva-linux-x86_64.tar.gz"),
    "windows": ("Ordiva.exe", "Ordiva-windows-x86_64.zip"),
    "macos": ("Ordiva", "Ordiva-macos-arm64.tar.gz"),
}
DOCS = {
    "PLAY": "玩家手册",
    "ACCEPTANCE": "验收报告",
    "BUILD": "构建与验证",
    "DECISIONS": "项目决策",
}


def go_env(target):
    return {"GOOS": "darwin" if target == "macos" else target,
            "GOARCH": {"js": "wasm", "ios": "arm64", "macos": "arm64"}.get(target, "amd64"),
            "CGO_ENABLED": "1" if target == "ios" else "0"}


def launcher(target):
    # Linux and macOS use the same launcher name inside their archives.
    return (OUT / "macos" if target == "macos" else OUT) / DESKTOP[target][0]


def run(*cmd, target="linux"):
    env = {**os.environ, **go_env(target)}
    return subprocess.check_output(cmd, env=env, cwd=ROOT).decode("utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def archive(path, prefix, contents):
    """Make reproducible archives with the executable bit set on the launcher."""
    with path.open("wb") as stream, gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tar:
            for name, data in sorted(contents.items()):
                if name.startswith("/") or ".." in Path(name).parts:
                    raise ValueError(name)
                info = tarfile.TarInfo(prefix + "/" + name)
                info.mode = 0o755 if name == "Ordiva" else 0o644
                # Pin timestamps to the release day for reproducible click-to-extract packages.
                info.mtime = int(os.environ.get("SOURCE_DATE_EPOCH", "1797811200"))
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    with tarfile.open(path) as tar:
        assert len(tar.getmembers()) == len(contents)
        for name, data in contents.items():
            item = tar.getmember(prefix + "/" + name)
            assert bool(item.mode & 0o111) == (name == "Ordiva")
            assert item.isfile() and tar.extractfile(item).read() == data


def windows_zip(path, contents):
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "1797811200"))
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in sorted(contents.items()):
            if Path(name).name != name:
                raise ValueError(name)
            entry = zipfile.ZipInfo("Ordiva/" + name, time.gmtime(max(315532800, epoch))[:6])
            # Keep UTF-8 names intact in both Explorer and Info-ZIP.
            entry.create_system = 3
            entry.external_attr = (0o100755 if name == "Ordiva.exe" else 0o100644) << 16
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(path) as archive:
        assert len(archive.infolist()) == len(contents)
        for name, data in contents.items():
            assert archive.read("Ordiva/" + name) == data


def notices(target="linux"):
    command = {"js": "./cmd/web", "ios": "./cmd/ios"}.get(target, "./cmd/ordiva")
    all_licenses = ["Ordiva · Third-party notices", "Bundled Go components and browser dependencies"]
    modules = set(run("go", "list", "-buildvcs=false", "-deps", "-f",
                      "{{with .Module}}{{.Path}}|{{.Version}}|{{.Dir}}{{end}}",
                      command, target=target).splitlines())
    sources = [("Go " + run("go", "env", "GOVERSION").strip(), Path(run("go", "env", "GOROOT").strip()))]
    for line in sorted(modules):
        if line and not line.startswith("ordiva|"):
            name, version, folder = line.split("|")
            sources.append((f"{name} {version}", Path(folder)))
    web = ROOT / "frontend"
    for key, pkg in json.loads((web / "package-lock.json").read_text())["packages"].items():
        if key and not pkg.get("dev"):
            sources.append((key.removeprefix("node_modules/") + " " + pkg["version"], web / key))
    for name, directory in sources:
        files = sorted(p for p in directory.iterdir() if p.is_file() and
                       p.name.lower().startswith(("license", "copying", "notice", "copyright")))
        if not files:
            raise RuntimeError(f"Review distribution notices for {name}")
        all_licenses.append("\n" + "=" * 64 + "\n" + name)
        for item in files:
            all_licenses.extend([item.name, item.read_text().strip()])
    return ("\n\n".join(all_licenses) + "\n").encode()


def reader(name):
    """Render native-language local documents, with no script or network dependencies."""
    title = DOCS[name]
    css = (ROOT / "scripts/doc.css").read_text()
    logo = base64.b64encode((ROOT / "frontend/public/mark.svg").read_bytes()).decode()
    body = run("pandoc", "--from=gfm", "--to=html5", "--wrap=none", f"docs/{name}.md")
    body = body.replace("<td>通过</td>", '<td class="pass">通过</td>')
    body = re.sub(r"<td>(未执行|受阻|失败)</td>", r'<td class="pending">\1</td>', body)
    headings = re.findall(r'<h2 id="([^"]+)">([^<]+)</h2>', body)
    nav = "".join(f'<a href="#{target}">{text}</a>' for target, text in headings)
    if nav:
        body = body.replace("</p>", f"</p>\n<nav>{nav}</nav>", 1)
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
<title>Ordiva · {title}</title><style>{css}</style></head><body>
<header><div><img src="data:image/svg+xml;base64,{logo}" alt=""><b>Ordiva</b><span>{title}</span></div></header>
<main>{body}</main></body></html>""".encode()


def desktop(target):
    exe, filename = DESKTOP[target]
    payload = {exe: launcher(target).read_bytes(), "LICENSE": (ROOT / "LICENSE").read_bytes(),
               "Third-Party-Notices.txt": notices(target)}
    for stem, title in DOCS.items():
        data = reader(stem)
        (OUT / (title + ".html")).write_bytes(data)
        payload[title + ".html"] = data
    # A plain text fallback for systems whose browser disables local HTML.
    play = (ROOT / "docs/PLAY.md").read_text(encoding="utf-8").split("## 独立练习与正式世界")[0]
    quick = re.sub(r"^#+ ", "", play, flags=re.MULTILINE).replace("**", "").replace("`", "")
    quick += "退出和恢复\n\n点击「设置与退出 → 保存并退出主机」，等待「世界已保存」。下次双击时恢复原档。\n"
    quick += "仅关闭浏览器标签页，Host 仍会运行。存档位于同目录的 Ordiva-data 文件夹中。\n"
    (OUT / "快速开始.txt").write_bytes(quick.encode())
    payload["快速开始.txt"] = quick.encode()
    path = OUT / filename
    if target == "windows":
        windows_zip(path, payload)
    else:
        archive(path, "Ordiva", payload)
    print("Verified", path.name, digest(path))
    return path


if __name__ == "__main__":
    desktop("linux")
