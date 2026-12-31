// Live: camera and microphone go to the slow loop on the computer; the chosen voice plays here or on its sound card.
import { $, show, toast, drawFaces, drawPeople, nameOf, forgetNames, words, drawField, facts, height } from "./app.js";

const SAY = { everyone: "Click a face", learning: "Learning this voice", following: "Following", away: "Out of view, still following by voice", lost: "This may no longer be them. Look at them again." };

export class Live {
  constructor() {
    this.status = { state: "everyone", voices: [] }; this.level = 0;
    this.wire(); this.levels = {};
  }
  wire() {
    $("go-live").addEventListener("click", () => this.start());
    for (const r of document.querySelectorAll("[name=output]")) r.addEventListener("change", () => this.choices());
  }

  enter(about) {
    this.about = about;
    show("live-start");
    $("room").value = this.level * 100;
    $("done").textContent = "Stop";
    $("laptop-choice").querySelector("input").disabled = about.phone;
    show("fast-row", about.follower);
    $("live-note").textContent = "Click a face to hear that person, about 1.6 s late. In a real room you still hear them directly too, so this is an experiment.";
    const glasses = location.hash === "#live-glasses";                               // only the Android experiment asks for this
    show("glasses-row", glasses);
    $("glasses").checked = glasses;
    this.choices();
  }
  leave() { this.stop(); }
  done() { this.stop(); this.enter(this.about); this.closed(); }
  closed() { for (const id of ["frame", "deck", "panel"]) show(id, false); }
  opened() { for (const id of ["frame", "deck", "panel"]) show(id); this.levels = {}; forgetNames(); words.offer(this.context && this.output === "page" ? this : null); }

  async choices() {
    const laptop = document.querySelector("[name=output]:checked").value === "laptop";
    show("devices", laptop);
    if (!laptop || $("mic").options.length) return;
    const { devices } = await fetch("/api/devices").then((r) => r.json());
    for (const [id, way] of [["mic", "in"], ["out", "out"]])
      $(id).replaceChildren(...devices.filter((d) => d[way]).map((d) => new Option(d.name, d.id, d[`default_${way}`], d[`default_${way}`])));
  }

  async start() {
    const output = document.querySelector("[name=output]:checked").value, glasses = $("glasses").checked;
    const button = $("go-live");
    button.disabled = true; button.textContent = "Starting…";
    try {
      this.fast = this.about.follower && $("fast").checked;
      this.output = output; this.glasses = glasses; this.running = true; this.rooms = []; this.voices = []; this.numbers = {}; this.boxes = [];
      if (!navigator.mediaDevices) throw new Error("This browser blocks the camera and microphone on this address.");
      const video = glasses ? false : { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 }, facingMode: this.about.phone ? "environment" : "user" };
      const audio = output === "page" ? { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false } : false;
      if (video || audio) this.media = await navigator.mediaDevices.getUserMedia({ video, audio });
      if (output === "page") await this.ear();
      await this.connect();
      this.send({ type: "start", output, glasses, fast: this.fast, mic: $("mic").value, out: $("out").value });
      await new Promise((ok, no) => { this.started = ok; this.failed = no; });
      this.send({ type: "mix", room: this.level, volume: 1 });
      show("live-start", false); this.opened(); show("video", !glasses); show("view", glasses);
      $("caption").textContent = glasses ? "Waiting for the glasses" : SAY.everyone;
      if (!glasses) await this.camera();
      this.wake = await navigator.wakeLock?.request("screen").catch(() => null);
      this.draw();
    } catch (e) {
      this.stop(); this.enter(this.about);
      toast(e.name === "NotAllowedError" ? "Allow the camera and microphone for this page, then try again."
        : e.name === "NotFoundError" ? "No camera or microphone was found." : e.message);
    } finally { button.disabled = false; button.textContent = "Start listening"; }
  }

  // -- sound in this page ---------------------------------------------------------------
  async ear(options = { preview: !this.fast, delay: this.fast ? 0.03 : 1.6 }) {
    this.context = new AudioContext({ sampleRate: 16000, latencyHint: "interactive" });
    await this.context.audioWorklet.addModule("ear.js");
    if (this.fast) await this.models();
    this.node = new AudioWorkletNode(this.context, "ear", { numberOfInputs: 1, outputChannelCount: [2], processorOptions: options });
    if (this.link) this.node.port.postMessage({ type: "model", port: this.link }, [this.link]);
    this.node.port.onmessage = ({ data }) => this.sound(data);
    this.context.createMediaStreamSource(new MediaStream(this.media.getAudioTracks())).connect(this.node).connect(this.context.destination);
    // Opened by our Chrome button, this page may not play sound until it has been clicked once.
    const wake = () => this.context?.resume(), asks = setTimeout(() => toast("Click anywhere on this page to start the sound.", 60), 700);
    for (const e of ["pointerdown", "keydown"]) addEventListener(e, wake);
    try { await wake(); } finally {
      clearTimeout(asks);
      for (const e of ["pointerdown", "keydown"]) removeEventListener(e, wake);
    }
    if ($("toast").textContent.startsWith("Click anywhere")) show("toast", false);
  }

  async models() {
    if (!this.about.runtime) throw new Error("The browser's sound runtime is missing. Restart the app with the internet on, or use the sound card.");
    const { port1, port2 } = new MessageChannel();
    this.link = port2;
    const load = (role, port) => new Promise((ok, no) => {
      const w = new Worker("model.js", { type: "module" });
      w.onmessage = ({ data: m }) => m.type === "loaded" ? ok(w) : m.type === "error" && no(new Error(m.text));
      w.onerror = () => no(new Error("The live model could not start in this browser."));
      w.postMessage({ type: "load", role, port }, port ? [port] : []);
    });
    [this.learner, this.follower] = await Promise.all([load("learn"), load("follow", port1)]);
    this.learner.onmessage = ({ data: m }) => m.type === "memory" ? this.follower?.postMessage(m, [m.data.buffer]) : m.type === "error" && toast(m.text);
    this.follower.onmessage = ({ data: m }) => {
      if (m.type === "ready") this.want();
      else if (m.type === "speed") this.numbers.step = `${m.typical.toFixed(1)} ms, worst ${m.worst.toFixed(1)} ms`;
      else if (m.type === "error") toast(m.text);
    };
  }

  sound(m) {
    if (!this.context) return;                                                  // a last message after Stop
    this.zero ??= this.context.currentTime - (m.at + 1600) / 16000;             // sample 0 on the context's clock
    this.binary(2, m.at, m.room);
    if (this.fast && m.focus) this.binary(3, m.at, m.played);
    const rms = (x) => Math.sqrt(x.reduce((s, v) => s + v * v, 0) / x.length);
    this.push(rms(m.room), m.focus ? rms(m.played) : 0);
    this.numbers.delay = Math.round(m.delay + ((this.context.outputLatency || this.context.baseLatency || 0) * 1000));
    this.numbers.late = m.late;
  }
  push(room, voice) {
    this.rooms.push(height(room)); this.voices.push(height(voice));
    if (this.rooms.length > 160) { this.rooms.shift(); this.voices.shift(); }
  }
  want() {
    const s = this.status.state;
    this.node?.port.postMessage({ type: "want", on: this.fast ? ["following", "away", "lost"].includes(s)
      : s === "following" || (s === "learning" && !this.status.lining_up) });
  }

  // -- the connection -------------------------------------------------------------------
  connect() {
    return new Promise((ok, no) => {
      const ws = this.ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/live`);
      ws.binaryType = "arraybuffer";
      ws.onopen = ok;
      ws.onerror = () => no(new Error("The connection to the app failed."));
      ws.onclose = () => { if (this.running && ws === this.ws) { this.failed?.(new Error("The connection closed.")); this.done(); toast("The connection to the app was lost."); } };
      ws.onmessage = ({ data }) => typeof data === "string" ? this.message(JSON.parse(data)) : this.bytes(data);
    });
  }
  send(m) { if (this.ws?.readyState === 1) this.ws.send(JSON.stringify(m)); }
  binary(kind, at, x) {
    if (this.ws?.readyState !== 1) return;
    const b = new ArrayBuffer(9 + x.length * 2), v = new DataView(b);
    v.setUint8(0, kind); v.setFloat64(1, at, true);
    for (let i = 0; i < x.length; i++) v.setInt16(9 + i * 2, Math.max(-1, Math.min(1, x[i])) * 32767, true);
    this.ws.send(b);
  }
  message(m) {
    if (m.type === "started") this.started?.();
    else if (m.type === "error") { if (this.started && $("frame").hidden) this.failed?.(new Error(m.text)); else toast(m.text); }
    else if (m.type === "faces") {
      if (this.glasses && !this.boxes.length && m.faces.length && this.status.state === "everyone") $("caption").textContent = SAY.everyone;
      this.boxes = m.faces;
    }
    else if (m.type === "state") {
      this.status = m; this.gains();
      if (m.notice) toast(m.notice);
      if (!this.fast || ["everyone", "learning"].includes(m.state)) this.want();       // a trained voice starts when learned
      const preview = !this.fast;
      if (!this.about_now) $("caption").textContent = m.state === "learning" ? (m.lining_up ? "Measuring the camera delay" : `${SAY.learning} ${Math.round(m.progress * 100)}%`)
        : preview && m.state === "away" ? "Out of view. The preview needs to see them, so you hear everyone." : SAY[m.state];
    } else if (m.type === "level") { this.push(m.room, m.played ?? 0); this.numbers.late = m.late; if (this.fast) this.numbers.step = `worst ${m.worst_ms} ms`; }
    else if (m.type === "card") this.numbers.card = `${m.card_ms} ms`;
  }
  bytes(data) {
    const v = new DataView(data), kind = v.getUint8(0);
    if (kind === 4) this.learner?.postMessage({ type: "learn", voice: new Float32Array(data.slice(2)), fresh: !!v.getUint8(1) });
    else if (kind === 5 || kind === 8) {
      const n = (data.byteLength - 9) / 2, voice = new Float32Array(n);
      for (let i = 0; i < n; i++) voice[i] = v.getInt16(9 + i * 2, true) / 32768;
      this.node?.port.postMessage({ type: "voice", second: kind === 8, at: v.getFloat64(1, true), voice }, [voice.buffer]);
    } else if (kind === 6) {
      const old = $("view").src;
      $("view").src = URL.createObjectURL(new Blob([data.slice(1)], { type: "image/jpeg" }));
      $("view").onload = () => { if (old) URL.revokeObjectURL(old); this.shape($("view").naturalWidth, $("view").naturalHeight); };
    }
  }

  // -- the camera -----------------------------------------------------------------------
  shape(w, h) { if (w && h) $("frame").style.setProperty("--shape", w / h); }
  async camera() {
    const video = $("video");
    video.removeAttribute("src"); video.srcObject = new MediaStream(this.media.getVideoTracks()); video.muted = true;
    await video.play();
    this.shape(video.videoWidth, video.videoHeight);
    const canvas = document.createElement("canvas"), g = canvas.getContext("2d");
    let making = 0, last = 0;
    const next = (now, info) => {
      if (!this.running) return;
      again();
      if (now - last < 32 || making > 1 || this.ws?.bufferedAmount > 500_000) return;           // up to about 30 a second
      last = now;
      const scale = Math.min(1, 1280 / video.videoWidth);
      canvas.width = video.videoWidth * scale; canvas.height = video.videoHeight * scale;
      g.drawImage(video, 0, 0, canvas.width, canvas.height);
      const age = Math.max(0, performance.now() - (info?.captureTime ?? now)) / 1000;
      const taken = this.output === "page" ? this.context.currentTime - (this.zero ?? NaN) - age : null, when = performance.now();
      making++;
      canvas.toBlob(async (blob) => {
        making--;
        if (!blob || this.ws?.readyState !== 1) return;
        const at = taken ?? age + (performance.now() - when) / 1000;
        if (!(at >= 0)) return;
        const head = new ArrayBuffer(9), v = new DataView(head);
        v.setUint8(0, 1); v.setFloat64(1, at, true);
        this.ws.send(await new Blob([head, blob]).arrayBuffer());
      }, "image/jpeg", 0.85);
    };
    const again = () => video.requestVideoFrameCallback ? video.requestVideoFrameCallback(next) : requestAnimationFrame((t) => next(t));
    again();
  }

  // -- choosing ------------------------------------------------------------------------
  pick(face) {
    if (!this.running) return;
    if (!face) { this.node?.port.postMessage({ type: "want", on: false }); this.send({ type: "everyone" }); }     // at once, whatever else is busy
    else if (this.fast && !this.boxes.some((f) => f.id === face) && this.status.voices.some((v) => v.face === face)) this.send({ type: "voice", id: this.status.voices.find((v) => v.face === face).id });
    else if (face !== this.status.face || this.status.also) { this.node?.port.postMessage({ type: "one" }); this.send({ type: "choose", face }); }
  }
  /** The people heard now: the chosen one, and perhaps a second. */
  get on() { const s = this.status; return s.state === "everyone" || s.face == null ? [] : s.also ? [s.face, s.also] : [s.face]; }
  also(id) {
    const [first, second] = this.on;
    if (id === first && second) return this.pick(second);                          // the first goes: the second becomes the only one
    this.node?.port.postMessage({ type: "one" });
    this.send({ type: "also", face: id === second ? null : id });
  }
  volume(id, v) { this.levels[id] = v; this.gains(); }
  gains() { const [a, b] = this.on; this.node?.port.postMessage({ type: "gain", gain: [this.levels[a] ?? 1, this.levels[b] ?? 1] }); }
  people(ids, notes = () => "") {
    drawPeople(ids.map((id) => ({ id, note: notes(id), off: !this.boxes.some((f) => f.id === id) })), { on: this.on, only: (id) => this.pick(id),
      also: this.fast || this.output === "laptop" ? null : (id) => this.also(id), level: (id) => this.levels[id] ?? 1, volume: (id, v) => this.volume(id, v), save: null });
    const slow = this.status.slow_ms > 330;                                          // measured: beyond this, pieces start to come too late
    show("advice", slow && !this.fast);
    if (slow) $("advice").textContent = "This computer is running slowly. Turn off Low Power Mode and close other apps for steadier sound.";
  }
  mix(room) {
    this.level = room;
    this.node?.port.postMessage({ type: "mix", room, volume: 1 });
    this.send({ type: "mix", room, volume: 1 });
  }

  draw() {
    if (!this.running) return;
    const s = this.status, waiting = s.state === "learning";
    drawFaces(this.boxes.map((f) => ({ id: f.id, box: f.box, label: nameOf(f.id) })), this.on, waiting, (id) => this.pick(id));
    const known = this.fast ? s.voices.map((v) => v.face) : [];                       // the follower can keep someone who has left
    this.people([...new Set([...this.boxes.map((f) => f.id), ...this.on, ...known])].sort((a, b) => a - b));
    drawField(this.rooms, s.state === "everyone" ? null : this.voices, null);
    const n = this.numbers;
    facts([n.delay && ["Delay", `about ${n.delay} ms, plus the microphone`], n.card && ["Sound card", n.card], n.step && ["Model step", n.step],
      n.late ? ["Late steps", String(n.late)] : null, s.lag_ms ? ["Camera delay, corrected", `${s.lag_ms} ms`] : null, s.slow_ms ? ["Lip model", `${s.slow_ms} ms`] : null]);
    this.frame = requestAnimationFrame(() => this.draw());
  }

  stop() {
    this.running = false; words.stop();
    cancelAnimationFrame(this.frame);
    const ws = this.ws; this.ws = null;
    ws?.close();
    this.node?.port.postMessage({ type: "end" });
    this.media?.getTracks().forEach((t) => t.stop());
    this.context?.close();
    this.learner?.terminate(); this.follower?.terminate();
    this.wake?.release?.();
    this.media = this.context = this.node = this.learner = this.follower = this.link = this.zero = this.wake = null;
    this.status = { state: "everyone", voices: [] };
    $("video").srcObject = null;
    $("faces").replaceChildren(); $("who").dataset.key = "";
  }
}
