"""The Chrome button: asks for little, ships everything it names, and looks for the app where the app is."""
import base64
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
BUTTON = ROOT / "extension"


def test_it_asks_only_for_the_tab_it_is_pressed_on():
    m = json.loads((BUTTON / "manifest.json").read_text(encoding="utf-8"))
    assert sorted(m["permissions"]) == ["activeTab", "scripting", "tabCapture"]
    assert m["host_permissions"] == ["http://localhost/*"] and "content_scripts" not in m


def test_the_app_knows_this_button_by_its_key():
    from focused_hearing.app import OURS
    key = base64.b64decode(json.loads((BUTTON / "manifest.json").read_text(encoding="utf-8"))["key"])
    assert OURS == "chrome-extension://" + "".join(chr(97 + int(c, 16)) for c in hashlib.sha256(key).hexdigest()[:32])


def test_every_file_it_names_is_there_and_nothing_comes_from_the_internet():
    m = json.loads((BUTTON / "manifest.json").read_text(encoding="utf-8"))
    page = (BUTTON / "help.html").read_text(encoding="utf-8")
    for name in [m["background"]["service_worker"], "help.html", "meet.js", *m["web_accessible_resources"][0]["resources"], *m["icons"].values(), *re.findall(r'src="([^"]+)"', page + (BUTTON / "pipe.html").read_text(encoding="utf-8"))]:
        assert (BUTTON / name).is_file(), name
    for file in [*BUTTON.glob("*.js"), BUTTON / "help.html"]:
        assert all("://localhost:" in u for u in re.findall(r"(?:https?|wss?)://[\w.:]+", file.read_text(encoding="utf-8"))), file


def test_every_problem_has_words():
    page, code = (BUTTON / "help.html").read_text(encoding="utf-8"), (BUTTON / "button.js").read_text(encoding="utf-8")
    used = set(re.findall(r'help\("(\w+)"\)', code)) | {"busy", "page"}
    assert used == set(re.findall(r'<section id="(\w+)"', page))


def test_it_looks_for_the_app_where_the_app_starts():
    port = re.search(r'"--port", type=int, default=(\d+)', (ROOT / "focused_hearing/cli.py").read_text(encoding="utf-8"))[1]
    assert f'APP = "http://localhost:{port}/"' in (BUTTON / "button.js").read_text(encoding="utf-8")
    page = (ROOT / "focused_hearing/web/screen.js").read_text(encoding="utf-8")
    assert "focused-hearing-tab" in page and "focused-hearing-free" in page
