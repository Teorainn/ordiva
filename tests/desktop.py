"""Exercise a packaged native launcher with a disposable profile."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def check(command, profile, expected):
    app = subprocess.Popen([*command, "--headless"], cwd=profile)
    launcher = profile / "Ordiva-data" / "launcher"
    try:
        for _ in range(600):
            if app.poll() is not None:
                raise RuntimeError(f"Host exited early ({app.returncode})")
            if launcher.exists() and launcher.stat().st_size:
                break
            time.sleep(0.05)
        else:
            raise RuntimeError("No launcher")
        link = urlsplit(launcher.read_text(encoding="ascii"))
        assert link.hostname == "127.0.0.1" and link.fragment.startswith("host=")
        key = ""

        def api(path, body=None):
            req = Request("http://" + link.netloc + "/api/" + path,
                          None if body is None else json.dumps(body).encode(),
                          headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
            with urlopen(req, timeout=10) as response:
                return json.load(response)

        key = api("join", {"Code": link.fragment[5:]})["Key"]
        game = api("state")["Game"]
        assert game["Tick"] == expected
        assert game["Side"] == game["Width"] == game["Height"] == 15
        assert game["Min"] == {"X": -7, "Y": -7}
        assert game["Rooms"][0]["Center"] == game["Clock"]["At"] == {"X": 0, "Y": 0}
        assert game["RuleVersion"] == "orbit-3"
        command_body = {"ID": "desktop_test_001", "World": game["ID"], "Cmd": {"Op": "step", "Amount": 6}}
        assert api("action", command_body)["OK"]
        game = api("state")["Game"]
        assert game["Tick"] == 6 and game["Units"]["h1"]["Bag"]["credit"] == 81
        assert api("stop", {})["OK"]
        assert app.wait(timeout=20) == 0
        assert not launcher.exists()
    finally:
        if app.poll() is None:
            app.kill()
            app.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("--wine")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "Ordiva test 群岛"
        root.mkdir()
        exe = shutil.copy2(args.exe, root / args.exe.name)
        cmd = ([args.wine] if args.wine else []) + [str(exe)]
        for tick in (0, 6):
            check(cmd, root, tick)
        print(args.exe.name, "passed startup, delivery, shutdown, reload and duplicate receipt")
