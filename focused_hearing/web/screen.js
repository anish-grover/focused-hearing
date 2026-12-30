// This screen: a shared tab instead of the camera and microphone. The lip model needs a second or more, so the sound
// plays 2 s late and the picture is held back just as long: the two stay together.
import { $, show, toast, drawFaces, drawWho, drawField, facts } from "./app.js";
import { Live } from "./live.js";

const DELAY = 2;
const READ = 0.055;         // seconds between pictures sent for lip reading: 15 a second read as well as 30, at half the work

export class Screen extends Live {
  wire() {
    $("go-screen").addEventListener("click", () => this.start());
    $("full").addEventListener("click", () => this.full());
    document.addEventListener("fullscreenchange", () => this.fulled());
    addEventListener("message", (e) => {                                             // from our Chrome button
      if (e.source !== window) return;
      if (e.data?.type === "focused-hearing-free" && this.running) this.done();
      if (e.data?.type === "focused-hearing-tab" && typeof e.data.id === "string") this.take(e.data.id);
    });
    if (Screen.possible()) document.body.dataset.takesTab = "1";
    for (const e of ["pointermove", "pointerdown", "keydown"]) addEventListener(e, () => this.awake());
  }
  static possible() { return !!navigator.mediaDevices?.getDisplayMedia && "MediaStreamTrackProcessor" in window; }

  enter(about) {
    this.about = about; this.fast = false; this.output = "page"; this.glasses = false;
    show("screen-start");
    $("room").value = this.level * 100;
    $("done").textContent = "Stop";
    const can = Screen.possible();
    $("go-screen").disabled = !can;
    $("screen-note").textContent = can ? "In the window that opens, choose a tab and leave “Also share tab audio” on."
      : "This needs Chrome or Edge on a computer.";
  }
  done() { this.stop(); show("frame", false); show("deck", false); this.enter(this.about); }

  async take(id) {
    if ($("tab-screen").hidden || $("go-screen").disabled && this.about) return;      // on a phone, or still starting
    $("tab-screen").click();
    if (this.running) this.done();
    await this.start(id);
  }

  /** The sound and picture of a tab: the one our Chrome button was pressed on, or the one chosen in the browser's window. */
  async tab(id) {
    if (id) {
      const from = { chromeMediaSource: "tab", chromeMediaSourceId: id };
      try {
        return await navigator.mediaDevices.getUserMedia({ audio: { mandatory: from }, video: { mandatory: { ...from, maxWidth: 1920, maxHeight: 1200, maxFrameRate: 30 } } });
      } finally { document.body.dataset.tab = "1"; }                                 // the button waits for this before it shows this page
    }
    const control = "CaptureController" in window ? new CaptureController() : undefined;
    const media = await navigator.mediaDevices.getDisplayMedia({
      ...(control && { controller: control }),
      video: { displaySurface: "browser", width: { max: 1920 }, height: { max: 1200 }, frameRate: { ideal: 30 } },
      audio: { suppressLocalAudioPlayback: true, echoCancellation: false, noiseSuppression: false, autoGainControl: false },
      selfBrowserSurface: "exclude", surfaceSwitching: "include", systemAudio: "exclude", monitorTypeSurfaces: "exclude",
    });
    try { control?.setFocusBehavior("no-focus-change"); } catch { /* the choice was already made */ }
    return media;
  }

  async start(id) {
    const button = $("go-screen");
    button.disabled = true; button.textContent = "Starting…";
    try {
      this.running = true; this.rooms = []; this.voices = []; this.numbers = {}; this.boxes = []; this.held = []; this.seen = []; this.faceless = 0;
      this.shown = null; this.clock = null; this.sent = -1; this.drawn = 0;
      this.media = await this.tab(id);
      const [sound] = this.media.getAudioTracks(), [picture] = this.media.getVideoTracks();
      if (!sound) throw new Error("That was shared without sound. Choose a tab, not a window, and leave “Also share tab audio” on.");
      picture.addEventListener("ended", () => { if (this.running) { this.done(); toast("Sharing stopped. The tab plays its own sound again."); } });
      await this.ear({ screen: true, preview: true, delay: DELAY });
      await this.connect();
      this.send({ type: "start", output: "page", screen: true });
      await new Promise((ok, no) => { this.started = ok; this.failed = no; });
      this.send({ type: "mix", room: this.level, volume: 1 });
      show("screen-start", false); show("frame"); show("deck"); show("video", false); show("view", false); show("held"); show("full");
      this.say("Click a face");
      this.pictures(picture);
      if (!id && sound.getSettings().suppressLocalAudioPlayback !== true) toast("This browser could not silence the tab, so you may hear it twice.", 10);
      this.wake = await navigator.wakeLock?.request("screen").catch(() => null);
      this.draw();
    } catch (e) {
      this.stop(); show("frame", false); show("deck", false); this.enter(this.about);
      if (e.name !== "NotAllowedError") toast(e.message);
      else if (id) toast("The browser did not hand over the tab. Press the button on it again.");
      else if (!/denied by user/i.test(e.message)) toast("The tab could not be shared. Allow screen recording for this browser in the computer's privacy settings.");
    } finally { button.disabled = !Screen.possible(); button.textContent = "Choose a tab"; }
  }

  // -- pictures ---------------------------------------------------------------------------
  pictures(track) {
    this.maker = new Worker("frames.js");
    this.maker.onmessage = ({ data: m }) => {
      if (m.type !== "picture" || !this.running || this.zero == null) return;
      const at = (m.taken - performance.timeOrigin) / 1000 + this.ahead() - this.zero;           // on the sound's clock
      if (!(at >= 0)) return;
      const blob = new Blob([m.jpeg], { type: "image/jpeg" });
      if (at - this.sent > READ && this.ws?.readyState === 1 && this.ws.bufferedAmount < 2_000_000) {
        this.sent = at;
        const all = new Uint8Array(9 + m.jpeg.byteLength), v = new DataView(all.buffer);
        v.setUint8(0, 1); v.setFloat64(1, at, true); all.set(new Uint8Array(m.jpeg), 9);
        this.ws.send(all);
      }
      this.held.push({ at, blob, w: m.w, h: m.h });
      while (this.held.length > 1 && this.held[0].at < at - 3) this.held.shift().image?.close();   // out of sight: nothing is drawn
    };
    const { readable } = new MediaStreamTrackProcessor({ track });
    this.maker.postMessage({ pictures: readable }, [readable]);
  }

  /** The sound clock minus the page's clock, in seconds, smoothed: the sound clock moves in small jumps. */
  ahead() {
    const now = this.context.currentTime - performance.now() / 1000;
    return this.clock = this.clock === null || Math.abs(now - this.clock) > 0.1 ? now : this.clock + (now - this.clock) * 0.02;
  }

  /** Draw the picture that belongs to the sound being heard now. */
  picture() {
    if (this.zero == null) return;
    const out = this.context.outputLatency || this.context.baseLatency || 0;
    const due = performance.now() / 1000 + this.ahead() - this.zero - out - DELAY + (this.status.lag_ms ?? -80) / 1000;
    for (const p of this.held) {
      if (p.at > due + 0.25) break;
      if (!p.wait && p.at > due - 0.1) p.wait = createImageBitmap(p.blob).then((i) => { if (p.gone) i.close(); else p.image = i; }, () => {});
    }
    let next = null;
    while (this.held.length && this.held[0].at <= due) {
      const p = this.held[0];
      if (!p.image && p.wait && this.held.length < 90) break;                      // still being unpacked
      this.held.shift();
      if (p.image) { next?.close(); next = p.image; this.shown = p.at; } else p.gone = true;
    }
    if (next) {
      const c = $("held");
      if (c.width !== next.width || c.height !== next.height) { c.width = next.width; c.height = next.height; this.shape(next.width, next.height); }
      c.getContext("2d", { alpha: false }).drawImage(next, 0, 0);
      next.close();
    }
    while (this.seen.length && this.seen[0].t <= (this.shown ?? -1) + 0.005) this.boxes = this.seen.shift().faces;
  }

  // -- messages and words -------------------------------------------------------------------
  message(m) {
    if (m.type === "faces") {
      this.seen.push(m);
      if (this.seen.length > 150) this.seen.shift();
      this.faceless = m.faces.length ? 0 : this.faceless || m.t;
      this.newest = m.t;
      return;
    }
    super.message(m);
  }
  say(text) { if ($("caption").textContent !== text) $("caption").textContent = text; }
  words() {                                                                          // about what is being shown now
    const s = this.status;
    if (s.state === "everyone") return this.faceless && this.newest - this.faceless > 4 ? "No face is big enough. Make the video larger in its tab." : "Click a face";
    if (this.boxes.some((f) => f.id === s.face)) this.present = performance.now();
    if (s.state === "away" || s.state === "lost" || performance.now() - (this.present ?? 0) > 1000) return "Not on screen. You hear everyone until they are back.";
    return s.small ? `Hearing only Person ${s.face}. Make their picture larger for a cleaner voice.` : `Hearing only Person ${s.face}`;
  }

  // -- the page ----------------------------------------------------------------------------
  pick(face) {
    if (!face && this.status.state === "everyone" && document.fullscreenElement) document.exitFullscreen();
    this.present = performance.now();
    super.pick(face);
  }
  draw() {
    if (!this.running) return;
    const s = this.status, name = (f) => `Person ${f.id}`;
    this.picture();
    this.say(this.words());
    drawFaces(this.boxes.map((f) => ({ id: f.id, box: f.box, label: name(f), quiet: f.small })), s.face, false, (id) => this.pick(id));
    const people = [...new Set([...this.boxes.map((f) => f.id), ...(s.face ? [s.face] : [])])].sort((a, b) => a - b);
    drawWho(people.map((id) => ({ id, label: `Person ${id}` })), s.state === "everyone" ? 0 : s.face, (id) => this.pick(id));
    this.frame = requestAnimationFrame(() => this.draw());
    if (performance.now() - this.drawn < 95) return;                                // the rest changes ten times a second
    this.drawn = performance.now();
    drawField(this.rooms, s.state === "everyone" ? null : this.voices, null);
    facts([["Everything plays", `${DELAY} s late, picture and sound together`], ["Picture moved by", `${s.lag_ms ?? -80} ms`], s.slow_ms ? ["Lip model", `${s.slow_ms} ms`] : null]);
  }

  async full() {
    if (document.fullscreenElement) return document.exitFullscreen();
    await document.querySelector("main").requestFullscreen({ navigationUI: "hide" }).catch(() => toast("Full screen is not allowed here."));
    navigator.keyboard?.lock?.(["Escape"]).catch(() => {});                          // Escape: everyone first, then leave
  }
  fulled() {
    const on = !!document.fullscreenElement;
    if (!on) navigator.keyboard?.unlock?.();
    $("full").textContent = on ? "Leave full screen" : "Full screen";
    this.awake();
  }
  awake() {
    document.body.classList.remove("idle");
    clearTimeout(this.idle);
    this.idle = setTimeout(() => document.body.classList.toggle("idle", !!document.fullscreenElement), 2500);
  }

  stop() {
    if (document.fullscreenElement) document.exitFullscreen();
    this.maker?.terminate();
    for (const p of this.held ?? []) { p.gone = true; p.image?.close(); }
    this.maker = null; this.held = []; this.seen = []; this.boxes = [];
    show("held", false); show("full", false);
    super.stop();
  }
}
