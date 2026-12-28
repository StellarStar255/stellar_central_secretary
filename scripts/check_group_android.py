"""Exercise the Android group view against three temporary TLS libraries."""

import base64, json, secrets, subprocess, sys, tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from secretary.server import Service
from secretary.mobile import digest
from secretary import federation

serial = sys.argv[1]
assert serial.startswith("emulator-")


def adb(*args):
    result = subprocess.run(
        ["adb", "-s", serial, *args], text=True, timeout=40, stdout=subprocess.PIPE
    )
    if result.returncode:
        raise RuntimeError(result.stdout)
    return result.stdout


with ExitStack() as stack:
    root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
    peers = []
    seen = []
    original = federation.search

    def record(mobile, query):
        seen.append(mobile.state["server_id"])
        result = original(mobile, query)
        if mobile.state["server_id"] == peers[1]["server_id"]:
            mobile.revoke("test")
        return result

    stack.enter_context(patch("secretary.federation.search", record))
    for name in ("Atlas", "Luna", "Orion"):
        service = Service(root / name)
        stack.callback(service.close)
        service.archive.configure("codex", False)
        service.archive.add(name, "Celestial chart")
        manager = service.mobile
        manager.enable(bind="127.0.0.1", advertise=False)
        cred = secrets.token_urlsafe(48)
        manager.state["devices"]["test"] = dict(
            name="Sample", created="fixture", hash=digest(cred)
        )
        port = manager.server.server_port
        url = "https://10.0.2.2:" + str(port)
        peers.append(
            dict(
                name=name,
                server_id=manager.state["server_id"],
                fingerprint=manager.fingerprint,
                credential=cred,
                url=url,
                urls=[url],
            )
        )
    args = base64.urlsafe_b64encode(json.dumps(peers).encode()).decode()
    result = adb(
        "shell",
        "am",
        "instrument",
        "-w",
        "-e",
        "groupFixture",
        args,
        "io.github.stellarstar255.secretary.android.checks/io.github.stellarstar255.secretary.android.Checks",
    )
    print(result)
    assert "checks=PASS" in result and sorted(seen) == sorted(
        p["server_id"] for p in peers[:2]
    ), seen
    print("PASS: both selected libraries queried once, third never queried")
