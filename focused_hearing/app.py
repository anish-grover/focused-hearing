"""The web app: clips, the live page, and the socket for glasses pictures.

Listens on this computer only, unless it is started for a phone; then every request needs the key.

Live messages. Text is JSON. Binary starts with one byte for the kind:
    1 picture        float64 seconds on the sound's clock, then a JPEG
    2 room sound     float64 sample number, then 16-bit samples        (page -> here)
    3 played sound   the same, for checking the lock                   (page -> here)
    4 voice sample   byte: new person?, then 32-bit floats             (here -> page)
    5 lip preview    float64 sample number, then 16-bit samples        (here -> page)
    6 glasses view   a JPEG                                            (here -> page)
    7 one stream     float64 sample number, byte: which stream, then 16-bit samples: a call's separate sounds (page -> here)
    8 second person  like 5, for the other person who is also heard    (here -> page)
"""
import asyncio
import contextlib
import hmac
import json
import struct
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from fastapi import FastAPI, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .clips import Shelf
from .ear import SR, installed, model_folder
from .models import Models

WEB, ASSETS = Path(__file__).parent / "web", Path(__file__).parent / "assets"
LARGEST = 300 * 1024 * 1024
POLICY = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; "
          "media-src 'self' blob:; worker-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
OURS = "chrome-extension://hpjfjchjndgolkinbhamglgbnndcgndd"          # our own Chrome button: its id comes from the key in extension/manifest.json
LOCAL = {"localhost", "127.0.0.1", "[::1]"}


def pcm(x):
    return (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()


def unpcm(b):
    return np.frombuffer(b, "<i2").astype(np.float32) / 32768


def create_app(models=None, key=None, hosts=None, follower=None, runtime=None):
    """key: needed by every request when set. hosts: names this app may be reached by."""
    models, hosts = models or Models(), set(hosts or LOCAL)
    follower = model_folder(follower)
    shelf = Shelf(lambda: models.falcon)

    @contextlib.asynccontextmanager
    async def life(_):
        yield
        shelf.clear()

    app = FastAPI(title="Focused Hearing", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, lifespan=life)
    app.state.busy, app.state.session, app.state.models = threading.Lock(), None, models
    app.state.closing = False

    def known_host(headers):
        host = headers.get("host", "")
        return (host.rsplit(":", 1)[0] if not host.endswith("]") else host) in hosts

    def has_key(cookies, headers, query):
        given = headers.get("x-key") or cookies.get("fh_key") or query.get("key") or ""
        return key is None or hmac.compare_digest(given.encode(), key.encode())

    def same_site(headers):
        origin = headers.get("origin")
        return origin is None or urlsplit(origin).netloc == headers.get("host")

    @app.middleware("http")
    async def guard(request: Request, go):
        if not known_host(request.headers):                          # stops other sites reaching us by renaming us
            return JSONResponse({"detail": "Unknown address"}, 421)
        if not has_key(request.cookies, request.headers, request.query_params):
            return JSONResponse({"detail": "Open the full address printed in the terminal, key included."}, 403)
        if request.method not in ("GET", "HEAD") and not same_site(request.headers):
            return JSONResponse({"detail": "Other websites cannot use this app."}, 403)
        if key and request.query_params.get("key") and request.url.path == "/":
            answer = RedirectResponse("/", 303)                      # get the key out of the address bar
            answer.set_cookie("fh_key", key, httponly=True, secure=True, samesite="strict")
            return answer
        answer = await go(request)
        answer.headers.update({"Content-Security-Policy": POLICY, "X-Content-Type-Options": "nosniff",
                               "Referrer-Policy": "no-referrer", "Cross-Origin-Opener-Policy": "same-origin",
                               "Cross-Origin-Embedder-Policy": "require-corp", "Cross-Origin-Resource-Policy": "same-origin"})
        answer.headers.setdefault("Cache-Control", "no-store" if request.url.path.startswith("/api") else "no-cache")
        return answer

    # -- clips ------------------------------------------------------------------------
    @app.get("/api/about")
    def about():
        return {"version": __version__, "models": models.state, "error": models.error,
                "follower": installed(follower), "runtime": bool(runtime), "phone": key is not None,
                "calls": True}

    @app.post("/api/clips", status_code=201)
    async def open_clip(file: UploadFile):
        kept = tempfile.NamedTemporaryFile(prefix="focused-hearing-", suffix=".upload", delete=False)
        size = 0
        try:
            with kept:
                while part := await file.read(1 << 20):
                    size += len(part)
                    if size > LARGEST:
                        raise HTTPException(413, "Files can be up to 300 MB.")
                    kept.write(part)
            if not size:
                raise HTTPException(400, "This file is empty.")
        except HTTPException:
            Path(kept.name).unlink(missing_ok=True)
            raise
        clip = await asyncio.to_thread(shelf.add, kept.name, Path(file.filename or "clip").name[:120])
        return clip.about()

    def find(i):
        clip = shelf.get(i)
        if not clip:
            raise HTTPException(404, "This clip is no longer open.")
        return clip

    @app.get("/api/clips/{i}")
    def clip_about(i: str):
        return find(i).about()

    @app.get("/api/clips/{i}/video")
    def clip_video(i: str):
        clip = find(i)
        if clip.stage == "reading" or not clip.video.exists():
            raise HTTPException(409, "Still reading this clip.")
        return FileResponse(clip.video, media_type="video/mp4")

    @app.get("/api/clips/{i}/sound/{n}")
    def clip_sound(i: str, n: int):
        file = find(i).folder / f"{n}.wav"
        if not file.exists():
            raise HTTPException(404, "There is no such voice in this clip.")
        return FileResponse(file, media_type="audio/wav")

    @app.delete("/api/clips/{i}", status_code=204)
    def clip_delete(i: str):
        if not shelf.remove(i):
            raise HTTPException(404, "This clip is no longer open.")
        return Response(status_code=204)

    # -- live -------------------------------------------------------------------------
    @app.get("/api/devices")
    def devices():
        try:
            import sounddevice as sd
            first = sd.default.device
            return {"devices": [{"id": n, "name": d["name"], "in": d["max_input_channels"] > 0, "out": d["max_output_channels"] > 0,
                                 "default_in": n == first[0], "default_out": n == first[1]} for n, d in enumerate(sd.query_devices())]}
        except Exception as e:
            return {"devices": [], "error": f"{type(e).__name__}"}

    @app.get("/api/follower/{name}")
    def follower_file(name: str):
        if name not in ("learn.onnx", "follow.onnx", "follower.json") or not installed(follower):
            raise HTTPException(404, "No trained live model is installed.")
        return FileResponse(follower / name)

    @app.websocket("/api/live")
    async def live(ws: WebSocket):
        ours = key is None and ws.headers.get("origin") == OURS       # only on this computer, never over the network
        if not (known_host(ws.headers) and (ours or same_site(ws.headers)) and ws.headers.get("origin")
                and has_key(ws.cookies, ws.headers, ws.query_params)):
            return await ws.close(4403)
        await ws.accept()
        for _ in range(80):                                          # stopped and started again: the old one is still closing
            if not app.state.closing:
                break
            await asyncio.sleep(0.1)
        if not app.state.busy.acquire(blocking=False):
            await ws.send_json({"type": "error", "text": "The live page is already open somewhere else. Close it there first."})
            return await ws.close(4409)
        try:
            await Live(ws, app, models, follower).run()
        finally:
            app.state.session = None
            app.state.busy.release()
            app.state.closing = False

    @app.websocket("/api/eyes")
    async def eyes(ws: WebSocket):
        """Pictures from the glasses app. They join the live page that is open now."""
        if not (known_host(ws.headers) and same_site(ws.headers) and has_key(ws.cookies, ws.headers, ws.query_params)):
            return await ws.close(4403)
        await ws.accept()
        ahead = None
        with contextlib.suppress(WebSocketDisconnect):
            while True:
                data = await ws.receive_bytes()
                if len(data) < 10 or data[0] != 1 or len(data) > 2_000_000:
                    continue
                taken, now = struct.unpack_from("<d", data, 1)[0], time.monotonic()
                gap = now - taken                                    # smallest gap = best guess of the two clocks' difference
                ahead = gap if ahead is None else min(ahead + 1e-4, gap)
                live = app.state.session
                if live:
                    live.glasses(taken + ahead - now, data[9:])

    if runtime:
        app.mount("/runtime", StaticFiles(directory=runtime))
    app.mount("/assets", StaticFiles(directory=ASSETS))
    app.mount("/", StaticFiles(directory=WEB, html=True))
    return app


class Live:
    """One open live page."""

    def __init__(self, ws, app, models, follower):
        self.ws, self.app, self.models, self.follower = ws, app, models, follower
        self.loop, self.out = asyncio.get_running_loop(), asyncio.Queue(maxsize=400)
        self.session = self.card = None
        self.preview = self.basic = not installed(follower)
        self.mix = (0.0, 1.0)

    def put(self, item):
        def add():
            if self.out.full():                                      # a stalled page must not fill the memory
                self.out.get_nowait()
            self.out.put_nowait(item)
        with contextlib.suppress(RuntimeError):
            self.loop.call_soon_threadsafe(add)

    def send(self, m):
        """From the slow loop: to the page, or straight to the sound card."""
        if isinstance(m, dict):
            if m["type"] == "state" and self.card and (m["state"] in ("everyone", "learning")
                                                       or self.preview and m["state"] in ("away", "lost")):
                self.card.send("everyone")
            return self.put(m)
        if self.card:
            return self.card.send(*m)
        if m[0] == "voice":
            self.put(struct.pack("<BB", 4, m[2]) + np.asarray(m[1], "<f4").tobytes())
        else:
            self.put(struct.pack("<Bd", 8 if m[0] == "second" else 5, m[1]) + pcm(m[2]))

    def from_card(self, m):
        s = self.session
        if m[0] == "sound" and s:
            _, index, room, played, worst, late = m
            s.sound(index, room)
            if played is not None:
                s.heard(index, played)
            self.put({"type": "level", "room": float(np.sqrt((room ** 2).mean())), "worst_ms": round(worst, 1), "late": late,
                      "played": None if played is None else float(np.sqrt((played ** 2).mean()))})
        elif m[0] == "ready":
            self.put({"type": "card", "ready": True, "card_ms": round(m[2], 1)})
        elif m[0] == "error":
            self.put({"type": "error", "text": f"The sound card could not be opened: {m[1]}"})

    def glasses(self, ago, jpeg):
        if self.session:
            self.session.picture(self.session.now + ago, jpeg)
            self.put(b"\x06" + jpeg)

    async def run(self):
        from .live import Session
        writer = asyncio.create_task(self.write())
        try:
            self.put({"type": "hello", "follower": not self.preview, "models": self.models.state})
            while True:
                m = await self.ws.receive()
                if m["type"] == "websocket.disconnect":
                    break
                if m.get("text"):
                    await self.order(json.loads(m["text"]), Session)
                elif m.get("bytes") and self.session:
                    self.data(m["bytes"])
        except (WebSocketDisconnect, json.JSONDecodeError, RuntimeError):
            pass
        finally:
            self.app.state.closing = True
            await asyncio.to_thread(self.stop)
            writer.cancel()

    async def write(self):
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            while True:
                m = await self.out.get()
                await (self.ws.send_json(m) if isinstance(m, dict) else self.ws.send_bytes(m))

    async def order(self, m, Session):
        kind = m.get("type")
        if kind == "start":
            await asyncio.to_thread(self.stop)
            self.put({"type": "wait", "text": "Loading the lip model"})
            try:
                await asyncio.to_thread(lambda: (self.models.falcon, self.models.prints))
            except Exception as e:
                return self.put({"type": "error", "text": f"The lip model could not be loaded ({type(e).__name__}). "
                                                          "The first start needs the internet to download 47 MB."})
            source = "call" if m.get("call") else "screen" if m.get("screen") else "glasses" if m.get("glasses") else "camera"
            shared = source in ("screen", "call")
            self.preview = self.basic or shared or not m.get("fast")
            self.session = await asyncio.to_thread(Session, self.models, self.send, self.preview, source)
            self.app.state.session = self
            if m.get("output") == "laptop" and not shared:
                from .sound import Card
                self.card = await asyncio.to_thread(Card, self.from_card, m.get("mic"), m.get("out"), str(self.follower), self.preview)
                self.card.send("mix", *self.mix)
            self.put({"type": "started", "output": "laptop" if self.card else "page"})
        elif kind == "stop":
            await asyncio.to_thread(self.stop)
        elif kind == "mix":
            self.mix = (float(np.clip(m.get("room", 0), 0, 1)), float(np.clip(m.get("volume", 1), 0, 2)))
            if self.card:
                self.card.send("mix", *self.mix)
        elif self.session:
            if kind == "everyone" and self.card:                      # first the ear, then the bookkeeping
                self.card.send("everyone")
            await asyncio.to_thread(self.session.order, m)

    def data(self, b):
        if len(b) < 10 or len(b) > 2_000_000:
            return
        kind, at = struct.unpack_from("<Bd", b)
        if not np.isfinite(at) or at < 0:
            return
        if kind == 1:
            # With the sound card, the page does not know the sound's clock: it sends the picture's age instead.
            self.session.picture(self.session.now - at if self.card else at, b[9:])
        elif kind in (2, 3) and not self.card and (len(b) - 9) % 2 == 0 and len(b) < 64_000:
            (self.session.sound if kind == 2 else self.session.heard)(int(at), unpcm(b[9:]))
        elif kind == 7 and not self.card and len(b) > 10 and len(b) % 2 == 0 and len(b) < 64_000 and b[9] < 8:
            self.session.stream(b[9], int(at), unpcm(b[10:]))

    def stop(self):
        card, session, self.card, self.session = self.card, self.session, None, None
        if card:
            card.close()
        if session:
            session.close()
