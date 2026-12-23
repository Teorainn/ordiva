"""Smoke-test the final release ZIP as an end user would use it.

This is deliberately standard-library only and runs the frozen EXE from an
unpacked copy in a separate working directory. It uses an isolated
LOCALAPPDATA and loopback port, advances the real tutorial through seven
ticks, checks the known economy milestones, and runs the isolated in-app
self-check.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ZIP = ROOT / "release" / "Ordiva-v0.2.0-alpha.3-win-x64.zip"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request(base: str, path: str, *, token: str | None = None,
            payload: dict | None = None, timeout: float = 5.0) -> tuple[int, bytes]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Accept": "application/json, text/html, */*"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["X-Ordiva-Token"] = token
    req = urllib.request.Request(base + path, data=data, headers=headers,
                                 method="GET" if data is None else "POST")
    try:
        with OPENER.open(req, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def request_json(base: str, path: str, **kwargs) -> tuple[int, dict]:
    status, body = request(base, path, **kwargs)
    try:
        return status, json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"{path} did not return JSON: {body[:200]!r}") from exc


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def verify_checksums(release_dir: Path) -> int:
    manifest = release_dir / "SHA256SUMS.txt"
    if not manifest.is_file():
        raise RuntimeError(f"Missing {manifest}")
    entries: list[tuple[str, str]] = []
    for line in manifest.read_text(encoding="ascii").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([^/\\]+)", line)
        if not match:
            raise RuntimeError(f"Malformed checksum line: {line!r}")
        entries.append((match.group(1), match.group(2)))
    if not entries:
        raise RuntimeError("SHA256SUMS.txt is empty")
    for expected, name in entries:
        target = release_dir / name
        if not target.is_file():
            raise RuntimeError(f"Checksum entry has no matching release file: {name}")
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if actual != expected:
            raise RuntimeError(f"SHA-256 mismatch: {name}")
    return len(entries)


def verify(release_zip: Path, *, keep: bool = False) -> dict:
    release_zip = release_zip.resolve()
    if not release_zip.is_file():
        raise RuntimeError(f"Release ZIP not found: {release_zip}")
    checksum_count = verify_checksums(release_zip.parent)

    work = ROOT / "build" / "release-verify"
    if work.exists():
        shutil.rmtree(work)
    extracted = work / "extracted"
    local = work / "localappdata"
    cwd = work / "cwd"
    cwd.mkdir(parents=True)
    log_path = work / "host.log"

    with zipfile.ZipFile(release_zip) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt ZIP member: {bad}")
        for info in archive.infolist():
            member = PurePosixPath(info.filename)
            if member.is_absolute() or ".." in member.parts or "\\" in info.filename or ":" in info.filename:
                raise RuntimeError(f"Unsafe ZIP member: {info.filename!r}")
        archive.extractall(extracted)

    matches = list(extracted.glob("*/Ordiva.exe"))
    if len(matches) != 1:
        raise RuntimeError(f"Expected one top-level Ordiva.exe, found {matches!r}")
    exe = matches[0]
    if not (exe.parent / "_internal").is_dir():
        raise RuntimeError("The unpacked app has no _internal directory")
    for name in ("LICENSE", "README.txt"):
        if not (exe.parent / name).is_file():
            raise RuntimeError(f"The unpacked app is missing {name}")

    version_result = subprocess.run([str(exe), "--version"], cwd=cwd,
                                    capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=30, check=False)
    if version_result.returncode != 0 or version_result.stdout.strip() != "Ordiva 0.2.0-alpha.3":
        raise RuntimeError(f"Unexpected --version result: {version_result.returncode} {version_result.stdout!r} {version_result.stderr!r}")

    port = free_port()
    environment = os.environ.copy()
    environment["LOCALAPPDATA"] = str(local)
    environment.pop("ORDIVA_DATA_DIR", None)
    proc: subprocess.Popen | None = None
    log_handle = log_path.open("w", encoding="utf-8", errors="replace")
    try:
        proc = subprocess.Popen([str(exe), "gui", "--host", "127.0.0.1", "--port", str(port), "--no-open"],
                                cwd=cwd, env=environment, stdout=log_handle, stderr=subprocess.STDOUT)
        base = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 45
        health: dict | None = None
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Frozen Host exited early with {proc.returncode}")
            try:
                status, candidate = request_json(base, "/api/health", timeout=1.0)
                if status == 200:
                    health = candidate
                    break
            except (OSError, RuntimeError, urllib.error.URLError):
                pass
            time.sleep(0.25)
        if health is None:
            raise RuntimeError("Timed out waiting for the frozen Host")
        if not (health.get("ok") and health.get("service") == "ordiva-v1.2" and health.get("tick") == 0):
            raise RuntimeError(f"Unexpected initial health: {health!r}")

        status, html = request(base, "/world")
        if status != 200 or b"world-assets/app.js" not in html or b"world-assets/style.css" not in html:
            raise RuntimeError("The packaged world page or its asset references are missing")
        for asset, minimum in (("app.js", 5000), ("style.css", 5000)):
            status, content = request(base, f"/world-assets/{asset}")
            if status != 200 or len(content) < minimum:
                raise RuntimeError(f"Packaged asset is missing or short: {asset} ({status}, {len(content)} bytes)")

        status, bootstrap = request_json(base, "/api/bootstrap")
        if status != 200 or not (bootstrap.get("ok") and bootstrap.get("player") == "owner" and bootstrap.get("admin")):
            raise RuntimeError(f"Could not bootstrap the local Host session: {status} {bootstrap!r}")
        token = bootstrap["token"]
        status, state0 = request_json(base, "/api/state?debug=1", token=token)
        if status != 200 or not (state0.get("ok") and state0.get("admin") and state0["view"]["tick"] == 0):
            raise RuntimeError("Initial authorized debug state did not load")

        tick_request_id = f"release-verify-{secrets.token_hex(4)}"
        status, receipt = request_json(base, "/api/tick", token=token,
                                       payload={"count": 7,
                                                "request_id": tick_request_id,
                                                "world_id": health["world_id"],
                                                "world_epoch": health["world_epoch"]})
        if status != 200 or not receipt.get("ok"):
            raise RuntimeError(f"Tick request failed: {status} {receipt!r}")
        status, health_after = request_json(base, "/api/health")
        if status != 200 or health_after.get("tick") != 7:
            raise RuntimeError(f"Frozen Host did not reach tick 7: {health_after!r}")
        status, state7 = request_json(base, "/api/state?debug=1", token=token)
        view = state7.get("view", {})
        wallets = [int(u.get("wallet", -1)) for u in view.get("units", {}).values()
                   if u.get("owner") == "owner" and "wallet" in u]
        core = [int(t.get("core_credit", -1)) for t in view.get("t3s", {}).values()
                if t.get("owner") == "owner" and "core_credit" in t]
        if status != 200 or view.get("tick") != 7 or 2 not in wallets or 150 not in core:
            raise RuntimeError(f"Tick-7 economy milestone missing: wallets={wallets!r}, core={core!r}")

        status, selfcheck = request_json(base, "/api/selftest", token=token, payload={}, timeout=45.0)
        if status != 200 or not (selfcheck.get("ok") and selfcheck.get("passed") == 7 and selfcheck.get("total") == 7 and selfcheck.get("isolated")):
            raise RuntimeError(f"Packaged in-app self-check failed: {status} {selfcheck!r}")

        data_dir = local / "Ordiva" / "worlds"
        for name in ("current.json", "sessions.json"):
            if not (data_dir / name).is_file():
                raise RuntimeError(f"The frozen app did not save {name} under LOCALAPPDATA")
        saved_world = json.loads((data_dir / "current.json").read_text(encoding="utf-8"))
        receipts = saved_world.get("command_receipts", {})
        if not any(str(key).endswith(":owner:" + tick_request_id)
                   and record.get("receipt", {}).get("action") == "tick"
                   and record.get("receipt", {}).get("ok") is True
                   for key, record in receipts.items()):
            raise RuntimeError("The frozen app did not commit its successful tick receipt with the world")
        if any(cwd.iterdir()):
            raise RuntimeError("The frozen app unexpectedly wrote into its working directory")

        summary = {
            "ok": True,
            "zip": release_zip.name,
            "checksums_verified": checksum_count,
            "exe_version": version_result.stdout.strip(),
            "service": health["service"],
            "rules_version": health["rules_version"],
            "tick_before": health["tick"],
            "tick_after": health_after["tick"],
            "tick7_wallets": wallets,
            "tick7_core_credit": core,
            "selftest": f"{selfcheck['passed']}/{selfcheck['total']}",
            "default_data_dir_verified": True,
        }
    except Exception:
        log_handle.flush()
        tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]
        print("Frozen Host log tail:", file=sys.stderr)
        print("\n".join(tail), file=sys.stderr)
        keep = True
        raise
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        log_handle.close()
        if not keep:
            shutil.rmtree(work, ignore_errors=True)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the final Ordiva Windows release ZIP")
    parser.add_argument("--zip", type=Path, default=DEFAULT_ZIP, help="release ZIP to unpack and test")
    parser.add_argument("--keep", action="store_true", help="keep extracted verification files under build/release-verify")
    args = parser.parse_args()
    try:
        summary = verify(args.zip, keep=args.keep)
    except Exception as exc:
        print(f"RELEASE VERIFY FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
