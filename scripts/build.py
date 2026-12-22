"""Build local targets. Publishing is a distinct, desktop-only operation."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

from package import DESKTOP, ROOT, OUT, desktop, digest, go_env, launcher, notices


def run(*args, **env):
    subprocess.run(args, cwd=ROOT, env={**os.environ, **env}, check=True)


def frontend(*options):
    subprocess.run(["npm.cmd" if os.name == "nt" else "npm", "run", "build", "--", *options],
                   cwd=ROOT / "frontend", check=True)


def native(target):
    exe = launcher(target)
    exe.parent.mkdir(exist_ok=True)
    flags = "-s -w" + (" -H=windowsgui" if target == "windows" else "")
    run("go", "build", "-trimpath", "-buildvcs=false", "-ldflags=" + flags,
        "-o", exe, "./cmd/ordiva", **go_env(target))
    return desktop(target)


def web():
    # Build into a fresh tree. No desktop credentials, evidence or saves.
    site = OUT / "web"
    frontend("--outDir", str(site), "--base", "./")
    sdk = Path(subprocess.check_output(["go", "env", "GOROOT"], text=True).strip())
    shutil.copyfile(sdk / "lib/wasm/wasm_exec.js", site / "wasm_exec.js")
    shutil.copyfile(ROOT / "platform/web/standalone.js", site / "standalone.js")
    shutil.copyfile(ROOT / "LICENSE", site / "LICENSE")
    (site / "Third-Party-Notices.txt").write_bytes(notices("js"))
    run("go", "build", "-trimpath", "-buildvcs=false", "-ldflags=-s -w",
        "-o", site / "ordiva.wasm", "./cmd/web", GOOS="js", GOARCH="wasm", CGO_ENABLED="0")
    html = site / "index.html"
    page = html.read_text(encoding="utf-8")
    scripts = '<script src="./wasm_exec.js"></script><script src="./standalone.js"></script>'
    if '<script type="module"' not in page:
        raise RuntimeError("Missing application entry point")
    html.write_text(page.replace('<script type="module"', scripts + '<script type="module"', 1), encoding="utf-8")
    print("Static site:", site)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("target", nargs="?", default="desktop",
                   choices=[*DESKTOP, "win", "desktop", "web", "ios", "all"])
    target = p.parse_args().target
    if target == "win":
        target = "windows"
    targets = [*DESKTOP, "web", "ios"] if target == "all" else (
        ["linux", "windows"] if target == "desktop" else [target])
    if "ios" in targets and (sys.platform != "darwin" or not shutil.which("xcrun")):
        p.error("iOS needs macOS with Xcode and the iPhoneOS SDK. Use desktop and web separately on Linux.")
    OUT.mkdir(exist_ok=True)
    if any(t != "web" for t in targets):
        frontend()
    archives = [native(t) for t in targets if t in DESKTOP]
    if archives:
        (OUT / "SHA256SUMS-desktop").write_text(
            "".join(f"{digest(f)}  {f.name}\n" for f in archives), encoding="ascii", newline="\n")
    if "web" in targets:
        web()
    if "ios" in targets:
        (OUT / "ios").mkdir(exist_ok=True)
        (OUT / "ios/Third-Party-Notices.txt").write_bytes(notices("ios"))
        run("bash", "platform/ios/build.sh")


if __name__ == "__main__":
    main()
