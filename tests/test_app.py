"""Who may use the app, and what happens to clips."""
import json
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from focused_hearing import media
from focused_hearing.app import OURS, create_app
from focused_hearing.models import Models


def client(tmp_path, **options):
    app = create_app(Models(), follower=tmp_path / "none", hosts={"testserver", "localhost"}, **options)
    return TestClient(app, base_url="https://testserver", follow_redirects=False)


def test_other_sites_and_names_are_refused(tmp_path):
    with client(tmp_path) as c:
        assert c.get("/api/about").status_code == 200
        assert c.get("/api/about", headers={"host": "evil.example"}).status_code == 421
        assert c.delete("/api/clips/x", headers={"origin": "https://evil.example"}).status_code == 403
        for headers in ({}, {"origin": "https://evil.example"}):
            with pytest.raises(WebSocketDisconnect), c.websocket_connect("/api/live", headers=headers) as ws:
                ws.receive_text()


def test_our_own_chrome_button_may_listen_but_never_over_the_network(tmp_path):
    ours = {"origin": OURS}
    with client(tmp_path) as c:
        with c.websocket_connect("/api/live", headers=ours) as ws:
            assert json.loads(ws.receive_text())["type"] == "hello"
        assert c.delete("/api/clips/x", headers=ours).status_code == 403                  # listening only
        with pytest.raises(WebSocketDisconnect), c.websocket_connect("/api/live", headers={"origin": OURS[:-1] + "a"}) as ws:
            ws.receive_text()
    with client(tmp_path, key="right") as c:
        with pytest.raises(WebSocketDisconnect), c.websocket_connect("/api/live?key=right", headers=ours) as ws:
            ws.receive_text()


def test_phone_mode_needs_the_key(tmp_path):
    with client(tmp_path, key="right") as c:
        assert c.get("/").status_code == 403 and c.get("/api/about?key=wrong").status_code == 403
        assert c.get("/api/about", headers={"x-key": "right"}).status_code == 200
        with pytest.raises(WebSocketDisconnect), c.websocket_connect("/api/eyes") as ws:
            ws.receive_text()
        r = c.get("/?key=right")
        assert r.status_code == 303 and r.headers["location"] == "/"
        cookie = r.headers["set-cookie"].lower()
        assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
        assert c.get("/").status_code == 200


def test_only_one_live_page_at_a_time(tmp_path):
    with client(tmp_path) as c:
        site = {"origin": "https://testserver"}
        with c.websocket_connect("/api/live", headers=site) as one:
            assert json.loads(one.receive_text())["type"] == "hello"
            with c.websocket_connect("/api/live", headers=site) as two:
                assert json.loads(two.receive_text())["type"] == "error"


def finished(c, i, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        about = c.get(f"/api/clips/{i}").json()
        if about["stage"] in ("ready", "failed"):
            return about
        time.sleep(0.1)
    raise AssertionError("too slow")


def test_bad_files_get_a_clear_answer(tmp_path):
    video = tmp_path / "blank.mp4"
    media._run(["-f", "lavfi", "-i", "color=gray:s=320x240:d=2", "-f", "lavfi", "-i", "sine=d=2", "-shortest", video])
    silent = tmp_path / "silent.mp4"
    media._run(["-f", "lavfi", "-i", "color=gray:s=320x240:d=2", silent])
    with client(tmp_path) as c:
        def send(name, data):
            r = c.post("/api/clips", files={"file": (name, data)})
            return finished(c, r.json()["id"]) if r.status_code == 201 else r
        assert send("a.mp4", b"").status_code == 400
        assert "could not be read" in send("a.mp4", b"not a video")["error"]
        assert "sound track" in send("s.mp4", silent.read_bytes())["error"]
        about = send("b.mp4", video.read_bytes())
        assert "No face" in about["error"]
        folder = c.app.state  # noqa: F841 (the clip's files are checked through the API)
        assert c.get(f"/api/clips/{about['id']}/sound/0").headers["content-type"] == "audio/wav"
        assert c.get(f"/api/clips/{about['id']}/sound/99").status_code == 404
        assert c.delete(f"/api/clips/{about['id']}").status_code == 204
        assert c.get(f"/api/clips/{about['id']}").status_code == 404


def test_a_file_name_cannot_become_an_ffmpeg_option(tmp_path):
    odd = tmp_path / "-i concat:x.mp4"
    odd.write_bytes(b"nothing")
    with pytest.raises(media.BadClip):
        media.prepare(odd, tmp_path / "out.mp4")


def test_even_crops_follow_the_clock_not_the_camera():
    from focused_hearing.faces import even
    times = np.arange(0, 4, 1 / 30)
    crops = [np.full((2, 2), round(t * 30), np.uint8) for t in times]
    got = even(times, crops, 3.0, 2.0)[:, 0, 0] / 30
    want = 1.0 + (np.arange(50) + 0.5) / 25
    assert np.abs(got - want).max() <= 0.5 / 30 + 1e-6
