// Runs inside a Google Meet call, only after the button is pressed on it. Draws a button over each face; the call's
// pictures and sounds go to the app on this computer, which says whose voice is whose.
//   Everyone       the call plays as always, untouched
//   One person     if the call sends people as separate sounds: only theirs plays, at once
//                  otherwise: the voice read from their lips, 2 s late, with the picture held back to match
(() => {
  if (globalThis.focusedHearing) return globalThis.focusedHearing.stop();                          // pressed again: stop
  const DELAY = 2, SLOTS = 6, EVERY = 40, READ = 0.055, WIDEST = 1920;
  const url = (f) => chrome.runtime.getURL(f), el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  let running = true, status = { state: "everyone", face: null }, boxes = [], seen = [], held = [], shown = null;
  let context, node, port, zero = null, clock = null, sent = -1, mode = "all", said = "", heardAt = performance.now(), present = 0, noisy = false;
  const slots = Array(SLOTS).fill(null), quieted = new Set();                                     // slot: { element, track, source }

  // -- what is drawn: inside a closed shadow root, so the page can neither see nor touch it --------
  const host = el("focused-hearing"), root = host.attachShadow({ mode: "closed" }), sheet = new CSSStyleSheet();
  sheet.replaceSync(`
    :host{all:initial;position:fixed;inset:0;z-index:2147483000;pointer-events:none;font:500 14px/1.3 system-ui,sans-serif;color:#0e0e12}
    canvas,#faces{position:absolute;inset:0;width:100%;height:100%}[hidden]{display:none!important}iframe{display:none}
    button{font:inherit;color:inherit;border:0;cursor:pointer;pointer-events:auto}:focus-visible{outline:3px solid #a47bff;outline-offset:2px}
    .face{position:absolute;background:none;padding:0;border-radius:22%;box-shadow:0 0 0 2px #fffc,0 2px 12px #0006;transition:box-shadow .2s}
    .face:hover{box-shadow:0 0 0 4px #fff,0 2px 12px #0006}.face.on{box-shadow:0 0 0 4px #5a14d6,0 0 0 6px #fff}
    .face b{position:absolute;left:50%;top:calc(100% + 7px);translate:-50% 0;white-space:nowrap;font-weight:600;background:#fff;padding:3px 9px;border-radius:7px}
    .face.on b{background:#5a14d6;color:#fff}
    #bar{position:absolute;left:50%;top:12px;translate:-50% 0;max-width:calc(100vw - 32px);display:flex;align-items:center;gap:10px;background:#fff;border-radius:14px;padding:7px 8px 7px 14px;box-shadow:0 4px 24px #0005;pointer-events:auto}
    #say{max-width:44ch}#bar button{padding:8px 13px;border-radius:9px;background:#edecf1;font-weight:600;white-space:nowrap}#bar button:hover{background:#dfdde7}
    #bar .main{background:#5a14d6;color:#fff}#bar .main:hover{background:#4a0db6}label{display:flex;align-items:center;gap:7px;color:#5d5b68;white-space:nowrap}input{width:84px;accent-color:#5a14d6}`);
  root.adoptedStyleSheets = [sheet];
  const late = el("canvas", { hidden: true }), faces = el("div", { id: "faces" }), say = el("span", { id: "say", role: "status", textContent: "Starting…" });
  const everyone = el("button", { textContent: "Everyone", className: "main", hidden: true, onclick: () => pick(null) });
  const others = el("input", { type: "range", min: 0, max: 100, value: 0, ariaLabel: "How much of the others to keep", oninput: () => { level(); node?.port.postMessage({ type: "room", room: others.value / 100 }); } });
  const mix = el("label", { hidden: true }, "Others", others);
  const app = el("button", { textContent: "Open in the app", hidden: true, onclick: () => { stop(); chrome.runtime.sendMessage({ type: "app" }); } });
  const frame = el("iframe", { src: url("pipe.html"), ariaHidden: "true" });
  root.append(late, faces, el("div", { id: "bar" }, say, everyone, mix, app, el("button", { textContent: "Stop", onclick: () => stop() })), frame);
  const place = () => (document.fullscreenElement ?? document.documentElement).append(host);       // stay visible in full screen
  document.documentElement.append(host);
  const tell = (text) => { if (text !== said) say.textContent = said = text; };

  // -- the call's sound ------------------------------------------------------------------------------
  function sounds() {
    const found = [...document.querySelectorAll("audio,video")].filter((e) => e.srcObject instanceof MediaStream && (!e.muted || quieted.has(e)))
      .flatMap((e) => e.srcObject.getAudioTracks().filter((t) => t.readyState === "live").slice(0, 1).map((track) => ({ element: e, track })));
    slots.forEach((s, k) => {
      if (s && !found.some((f) => f.element === s.element && f.track === s.track)) {
        s.source.disconnect();
        if (quieted.delete(s.element)) { s.element.muted = false; s.element.volume = s.volume ?? 1; }    // or it would look like one the page silenced
        slots[k] = null;
      }
    });
    for (const f of found) {
      if (slots.some((s) => s?.element === f.element)) continue;
      const k = slots.indexOf(null);
      if (k < 0) break;
      f.source = context.createMediaStreamSource(new MediaStream([f.track]));
      f.source.connect(node, 0, k);
      slots[k] = f;
    }
    level();
  }
  /** Which of the call's own sounds play. Silenced ones are marked, so that Stop gives back exactly those. */
  function level() {
    slots.forEach((s, k) => {
      if (!s) return;
      const part = mode === "all" || (mode === "direct" && k === status.stream) ? 1 : mode === "direct" ? others.value / 100 : 0;
      if (part === 1) { if (quieted.delete(s.element)) { s.element.muted = false; s.element.volume = s.volume ?? 1; } return; }
      if (!quieted.has(s.element)) { s.volume = s.element.volume; quieted.add(s.element); }
      s.element.muted = part === 0; s.element.volume = part * (s.volume ?? 1);
    });
  }
  function route() {
    const one = !["everyone"].includes(status.state) && status.face != null;
    mode = !one ? "all" : status.stream != null ? "direct" : status.state === "following" || status.state === "learning" ? "late" : "all";
    node?.port.postMessage({ type: "want", on: mode === "late" });
    if (node) level();
    late.hidden = mode !== "late";
    everyone.hidden = mix.hidden = !one;
  }
  function binary(kind, at, x, k) {
    const head = k === undefined ? 9 : 10, b = new ArrayBuffer(head + x.length * 2), v = new DataView(b);
    v.setUint8(0, kind); v.setFloat64(1, at, true);
    if (k !== undefined) v.setUint8(9, k);
    for (let i = 0; i < x.length; i++) v.setInt16(head + i * 2, Math.max(-1, Math.min(1, x[i])) * 32767, true);
    port.postMessage(b, [b]);
  }

  // -- the call's pictures: each video, drawn where it stands on the page ------------------------------
  const mirrored = (v) => { for (let e = v, n = 0; e && n < 3; e = e.parentElement, n++) if (new DOMMatrix(getComputedStyle(e).transform).a < 0) return true; return false; };
  function tiles() {
    return [...document.querySelectorAll("video")].flatMap((v) => {
      const r = v.getBoundingClientRect();
      if (!v.videoWidth || v.paused || r.height < 80 || r.right < 0 || r.bottom < 0 || r.left > innerWidth || r.top > innerHeight || mirrored(v)) return [];     // mirrored: that is you
      const fit = getComputedStyle(v).objectFit, w = v.videoWidth, h = v.videoHeight;
      if (fit === "fill") return [{ v, s: [0, 0, w, h], d: [r.left, r.top, r.width, r.height] }];
      const k = (fit === "cover" ? Math.max : Math.min)(r.width / w, r.height / h);
      if (fit === "cover") return [{ v, s: [(w - r.width / k) / 2, (h - r.height / k) / 2, r.width / k, r.height / k], d: [r.left, r.top, r.width, r.height] }];
      return [{ v, s: [0, 0, w, h], d: [r.left + (r.width - w * k) / 2, r.top + (r.height - h * k) / 2, w * k, h * k] }];
    });
  }
  const paper = new OffscreenCanvas(16, 16), pen = paper.getContext("2d", { alpha: false });
  let making = 0, list = [], listed = 0;
  function picture() {
    if (!running || zero === null || making > 2) return;
    if (performance.now() - listed > 250) { list = tiles(); listed = performance.now(); }
    const at = context.currentTime - zero, scale = Math.min(1, WIDEST / innerWidth), w = Math.round(innerWidth * scale), h = Math.round(innerHeight * scale);
    const send = at - sent > READ;
    if (!list.length || at < 0 || (!send && mode !== "late")) return;
    if (paper.width !== w || paper.height !== h) { paper.width = w; paper.height = h; }
    pen.fillStyle = "#202124"; pen.fillRect(0, 0, w, h);
    for (const t of list) pen.drawImage(t.v, ...t.s, ...t.d.map((x) => x * scale));
    const areas = list.map((t) => t.d.map((x) => x * scale));
    if (send) sent = at;
    making++;
    paper.convertToBlob({ type: "image/jpeg", quality: 0.88 }).then(async (blob) => {
      if (!running) return;
      held.push({ at, blob, areas, w, h });
      while (held.length > 1 && held[0].at < at - 3) held.shift().image?.close();
      if (!send) return;
      const all = new Uint8Array(9 + blob.size), v = new DataView(all.buffer);
      v.setUint8(0, 1); v.setFloat64(1, at, true); all.set(new Uint8Array(await blob.arrayBuffer()), 9);
      port.postMessage(all.buffer, [all.buffer]);
    }).catch(() => {}).finally(() => making--);
  }

  // -- drawing -----------------------------------------------------------------------------------------
  function hold() {                                                                    // the picture that goes with the sound heard now
    const now = context.currentTime - performance.now() / 1000;
    clock = clock === null || Math.abs(now - clock) > 0.1 ? now : clock + (now - clock) * 0.02;
    const due = performance.now() / 1000 + clock - zero - (context.outputLatency || 0) - DELAY + (status.lag_ms ?? 0) / 1000;
    for (const p of held) {
      if (p.at > due + 0.25) break;
      if (!p.wait && p.at > due - 0.1) p.wait = createImageBitmap(p.blob).then((i) => { if (p.gone) i.close(); else p.image = i; }, () => {});
    }
    let next = null;
    while (held.length && held[0].at <= due) {
      const p = held[0];
      if (!p.image && p.wait && held.length < 90) break;
      held.shift();
      if (p.image) { next?.image.close(); next = p; shown = p.at; } else p.gone = true;
    }
    if (!next) return;
    if (late.width !== next.w || late.height !== next.h) { late.width = next.w; late.height = next.h; }
    const g = late.getContext("2d");
    g.clearRect(0, 0, next.w, next.h);
    for (const [x, y, w, h] of next.areas) g.drawImage(next.image, x, y, w, h, x, y, w, h);
    next.image.close();
  }
  function draw() {
    if (!running) return;
    requestAnimationFrame(draw);
    if (zero === null) return;
    if (mode === "late") {
      hold();
      while (seen.length && seen[0].t <= (shown ?? -1) + 0.005) boxes = seen.shift().faces;
    } else if (seen.length) { boxes = seen.at(-1).faces; seen = []; }
    const here = new Set(boxes.map((f) => String(f.id)));
    for (const b of [...faces.children]) if (!here.has(b.dataset.id)) b.remove();
    for (const f of boxes) {
      let b = [...faces.children].find((x) => x.dataset.id === String(f.id));
      if (!b) {
        b = el("button", { className: "face", onclick: () => pick(f.id), ariaLabel: `Hear only Person ${f.id}` }, el("b", { textContent: `Person ${f.id}` }));
        b.dataset.id = f.id; faces.append(b);
      }
      const [l, t, r, m] = f.box;
      b.style.cssText = `left:${l * 100}%;top:${t * 100}%;width:${(r - l) * 100}%;height:${(m - t) * 100}%`;
      b.classList.toggle("on", f.id === status.face); b.ariaPressed = f.id === status.face;
    }
    if (boxes.some((f) => f.id === status.face)) present = performance.now();
    tell(words());
  }
  function words() {
    const who = `Person ${status.face}`, s = status;
    if (!slots.some(Boolean)) return "This call's sound was not found here. You can open it in the app instead.";
    if (s.state === "everyone") return boxes.length || performance.now() - heardAt < 6000 ? "Click a face to hear only them" : "No face is large enough. Turn on cameras, or pin someone.";
    if (mode === "direct") return s.stream < 0 ? `Hearing only ${who}. They are not talking now.` : `Hearing only ${who}, with no delay`;
    if (mode === "all" || performance.now() - present > 1000 && s.state !== "learning") return `${who} is not in view. You hear everyone until they are back.`;
    return `Hearing only ${who}, 2 s late` + (s.small ? ". Pin them for a cleaner voice." : "");
  }
  function pick(face) {
    if (face != null && face === status.face) return;
    present = performance.now();
    if (face == null) { status = { ...status, state: "everyone", face: null, stream: null }; route(); }
    port?.postMessage(face == null ? { type: "everyone" } : { type: "choose", face });
  }
  const key = (e) => { if (e.key === "Escape" && status.face != null) pick(null); };

  // -- the app -----------------------------------------------------------------------------------------
  function message(m) {
    if (m instanceof ArrayBuffer) {
      const v = new DataView(m);
      if (v.getUint8(0) !== 5) return;
      const voice = Float32Array.from({ length: (m.byteLength - 9) / 2 }, (_, i) => v.getInt16(9 + i * 2, true) / 32768);
      return node?.port.postMessage({ type: "voice", at: v.getFloat64(1, true), voice }, [voice.buffer]);
    }
    if (m.type === "faces") { seen.push(m); if (seen.length > 150) seen.shift(); if (m.faces.length) heardAt = performance.now(); }
    else if (m.type === "state") { status = m; route(); }
    else if (m.type === "started") begin().catch((e) => stop(`Focused Hearing could not start: ${e.message}`));
    else if (m.type === "error") { noisy = true; stop(m.text); }
    else if (m.type === "closed" && running && !noisy) stop("The Focused Hearing app stopped. Start it again, then press the button.");
    else if (m.type === "wait") tell(m.text + "…");
    else if (m.type === "open") port.postMessage({ type: "start", output: "page", call: true });
  }
  const timers = [];
  async function begin() {
    context = new AudioContext({ sampleRate: 16000, latencyHint: "interactive" });
    await context.audioWorklet.addModule(url("ear.js"));
    node = new AudioWorkletNode(context, "call-ear", { numberOfInputs: SLOTS, outputChannelCount: [2], processorOptions: { delay: DELAY, inputs: SLOTS } });
    node.connect(context.destination);
    node.port.onmessage = ({ data: m }) => {
      if (!running) return;
      zero ??= context.currentTime - (m.at + 1600) / 16000;
      binary(2, m.at, m.room);
      if (m.parts.length > 1) for (const [k, x] of m.parts) binary(7, m.at, x, k);
    };
    context.resume();                                                                  // you clicked to join, so sound is allowed
    sounds();
    app.hidden = slots.some(Boolean);
    timers.push(setInterval(() => { sounds(); app.hidden = slots.some(Boolean); }, 500), setInterval(picture, EVERY));
    heardAt = performance.now();
    draw();
  }
  function stop(why) {
    if (!running) return;
    running = false; mode = "all";
    if (node) level();
    timers.forEach(clearInterval);
    removeEventListener("keydown", key, true); document.removeEventListener("fullscreenchange", place);
    port?.postMessage("end"); node?.port.postMessage({ type: "end" }); context?.close();
    for (const p of held) { p.gone = true; p.image?.close(); }
    held = []; delete globalThis.focusedHearing;
    if (typeof why !== "string") return host.remove();
    faces.remove(); late.remove(); mix.hidden = everyone.hidden = true; say.textContent = why;
    setTimeout(() => host.remove(), 9000);
  }
  globalThis.focusedHearing = { stop };
  addEventListener("keydown", key, true);
  document.addEventListener("fullscreenchange", place);
  frame.addEventListener("load", () => {
    const c = new MessageChannel();
    port = c.port1; port.onmessage = ({ data }) => running && message(data);
    frame.contentWindow.postMessage("", url("").slice(0, -1), [c.port2]);
  }, { once: true });
})();
