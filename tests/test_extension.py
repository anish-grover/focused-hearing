"""The Chrome button: asks for little, ships everything it names, and looks for the app where the app is."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
BUTTON = ROOT / "extension"


def test_it_asks_only_for_the_tab_it_is_pressed_on():
    m = json.loads((BUTTON / "manifest.json").read_text())
    assert sorted(m["permissions"]) == ["activeTab", "scripting", "tabCapture"]
    assert m["host_permissions"] == ["http://localhost/*"] and "content_scripts" not in m


def test_every_file_it_names_is_there_and_nothing_comes_from_the_internet():
    m = json.loads((BUTTON / "manifest.json").read_text())
    page = (BUTTON / "help.html").read_text()
    for name in [m["background"]["service_worker"], "help.html", *m["icons"].values(), *re.findall(r'src="([^"]+)"', page)]:
        assert (BUTTON / name).is_file(), name
    for file in [*BUTTON.glob("*.js"), BUTTON / "help.html"]:
        assert all(u.startswith("http://localhost:") for u in re.findall(r"https?://[\w.:]+", file.read_text())), file


def test_every_problem_has_words():
    page, code = (BUTTON / "help.html").read_text(), (BUTTON / "button.js").read_text()
    used = set(re.findall(r'help\("(\w+)"\)', code)) | {"busy", "page"}
    assert used == set(re.findall(r'<section id="(\w+)"', page))


def test_it_looks_for_the_app_where_the_app_starts():
    port = re.search(r'"--port", type=int, default=(\d+)', (ROOT / "focused_hearing/cli.py").read_text())[1]
    assert f'APP = "http://localhost:{port}/"' in (BUTTON / "button.js").read_text()
    page = (ROOT / "focused_hearing/web/screen.js").read_text()
    assert "focused-hearing-tab" in page and "focused-hearing-free" in page
