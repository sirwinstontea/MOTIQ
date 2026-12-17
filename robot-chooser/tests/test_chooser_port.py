"""robot-chooser listens on one port. Every place that names it must agree with server.py, so it cannot drift
onto the digital twin's port (8770) again."""
import re

import pytest

from conftest import REPO

# file -> patterns with one group: the chooser port as that file writes it
PLACES = {
    "robot-chooser/robot_chooser/cli.py": [r"default=(\d+)\)   # 8770 = digital twin"],
    "robot-chooser/robot_chooser/__main__.py": [r"serve \[--port (\d+)\]"],
    "robot-chooser/robot_chooser/static/README.md": [r"served by `server.py` on port (\d+)"],
    "robot-chooser/README.md": [r"127\.0\.0\.1:(\d+)/?", r"Port (\d+) because"],
    "bridge/start_stack.sh": [r"robot-chooser \(arm catalog[^\n]*127\.0\.0\.1:(\d+)", r"robot_chooser serve --port (\d+)"],
    "bridge/motiq_bridge.py": [r'ROBOT_CHOOSER_URL", "http://127\.0\.0\.1:(\d+)"'],
    "desktop/scripts/start_stack.py": [r'CHOOSER_PORT", "(\d+)"'],
    "desktop/src/main.js": [r"chooser: (\d+)"],
    "groky-app/.env.example": [r"Example: http://[\d.]+:(\d+)  \(never 127\.0\.0\.1"],
    "groky-app/src/lib/chooser.ts": [r"robot-chooser URL in Settings \(e\.g\. http://[\d.]+:(\d+)\)"],
    "groky-app/src/lib/robotCatalog.ts": [r"robot-chooser \(\.\./robot-chooser, 127\.0\.0\.1:(\d+)\)"],
    "groky-app/src/components/Settings.tsx": [r'placeholder="http://127\.0\.0\.1:(\d+)"'],
    "README.md": [r"robot-chooser :(\d+)<br/>", r"robot-chooser\]\(robot-chooser\)[^\n]*\| (\d+) \(loopback\) \|", r"\| (\d+) \| robot-chooser UI and API"],
}


def chooser_port() -> str:
    m = re.search(r"def serve\(ch: Chooser, host: str = \"127\.0\.0\.1\", port: int = (\d+)\)",
                  (REPO / "robot-chooser/robot_chooser/server.py").read_text(encoding="utf-8"))
    assert m, "server.py serve() default port not found"
    return m.group(1)


def test_server_default_is_8771():
    assert chooser_port() == "8771"      # 8770 belongs to the digital twin service


@pytest.mark.parametrize("rel", sorted(PLACES))
def test_every_mention_matches_the_server(rel):
    text = (REPO / rel).read_text(encoding="utf-8")
    want = chooser_port()
    found = []
    for pat in PLACES[rel]:
        found += re.findall(pat, text)
    assert found, f"{rel}: no chooser port mention matched, update PLACES if the wording changed"
    assert set(found) == {want}, f"{rel}: chooser port {sorted(set(found))}, server.py says {want}"


def test_digital_twin_port_is_not_given_to_the_chooser():
    for rel in PLACES:
        text = (REPO / rel).read_text(encoding="utf-8")
        for line in text.splitlines():
            if re.search(r"chooser", line, re.I) and "digital" not in line.lower() and "twin" not in line.lower():
                assert "8770" not in line, f"{rel}: {line.strip()}"
