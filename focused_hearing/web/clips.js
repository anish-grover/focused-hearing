// Clips: every voice plays in step all the time; choosing a person only changes which one is loud.
import { $, show, toast, drawFaces, drawWho, drawField, facts, height } from "./app.js";

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

export class Clips {
  constructor() {
    this.clip = null; this.chosen = 0; this.level = 0; this.turn = 0;
    $("file").addEventListener("change", (e) => { if (e.target.files[0]) this.open(e.target.files[0]); e.target.value = ""; });
    const stage = $("stage");
    const live = () => document.body.dataset.mode === "live";
    addEventListener("dragover", (e) => { e.preventDefault(); if (!live()) stage.classList.add("drag"); });
    addEventListener("dragleave", (e) => { if (!e.relatedTarget) stage.classList.remove("drag"); });
    addEventListener("drop", (e) => { e.preventDefault(); stage.classList.remove("drag"); if (!live() && e.dataTransfer.files[0]) this.open(e.dataTransfer.files[0]); });
    $("work-cancel").addEventListener("click", () => this.done());
    $("play").addEventListener("click", () => this.toggle());
    $("seek").addEventListener("input", () => this.seek($("seek").value / 1000 * this.length));
    this.video = $("video");
  }

  enter() {
    this.video.srcObject = null; this.video.muted = true; this.video.loop = false;
    $("room").value = this.level * 100;
    $("done").textContent = "New clip";
    if (this.clip?.stage === "ready") this.ready(); else show("clip-start");
  }
  leave() { this.pause(); cancelAnimationFrame(this.frame); if (this.clip && this.clip.stage !== "ready") this.close(); }
  done() { this.close(); show("work", false); show("frame", false); show("deck", false); show("clip-start"); }
  close() {
    this.turn++; this.pause(); cancelAnimationFrame(this.frame);
    if (this.clip) fetch(`/api/clips/${this.clip.id}`, { method: "DELETE" }).catch(() => {});
    this.request?.abort(); this.clip = null; this.sounds = null; this.chosen = 0;
    this.video.removeAttribute("src"); this.video.load();
    $("faces").replaceChildren(); $("who").dataset.key = ""; facts([]);
  }

  work(title, progress) {
    $("work-title").textContent = title;
    const p = Math.round(progress * 100);
    $("work").querySelector("i").style.width = `${p}%`;
    $("work").querySelector("[role=progressbar]").setAttribute("aria-valuenow", p);
  }

  async open(file) {
    if (this.clip || this.request) this.close();
    if (file.size > 300 * 1024 * 1024) return toast("Files can be up to 300 MB.");
    const turn = ++this.turn;
    this.context ??= new AudioContext();                        // made during the click, so browsers allow sound
    show("clip-start", false); show("frame", false); show("deck", false); show("work");
    this.work("Reading the clip", 0);
    try {
      const form = new FormData();
      form.append("file", file);
      this.request = new AbortController();
      const answer = await fetch("/api/clips", { method: "POST", body: form, signal: this.request.signal });
      this.request = null;
      let clip = await answer.json();
      if (!answer.ok) throw new Error(clip.detail || "This file could not be opened.");
      if (turn !== this.turn) return fetch(`/api/clips/${clip.id}`, { method: "DELETE" });
      this.clip = clip;
      const names = { reading: "Reading the clip", faces: "Finding everyone", voices: "Separating each voice" };
      while (!["ready", "failed"].includes(clip.stage)) {
        this.work(names[clip.stage], clip.progress);
        await wait(350);
        if (turn !== this.turn) return;
        clip = await fetch(`/api/clips/${clip.id}`).then((r) => r.json());
        if (turn !== this.turn) return;
        this.clip = clip;
      }
      if (clip.stage === "failed") throw new Error(clip.error);
      this.work("Loading the sounds", 1);
      const ids = [0, ...clip.people.map((p) => p.id)];
      const sounds = await Promise.all(ids.map(async (n) => {
        const data = await fetch(`/api/clips/${clip.id}/sound/${n}`).then((r) => r.arrayBuffer());
        return [n, await this.context.decodeAudioData(data)];
      }));
      if (turn !== this.turn) return;
      this.sounds = new Map(sounds);
      this.length = this.sounds.get(0).duration;
      this.shapes = new Map(sounds.map(([n, b]) => [n, this.shape(b)]));
      this.chosen = 0;
      this.video.src = `/api/clips/${clip.id}/video`;
      this.ready();
    } catch (e) {
      if (turn !== this.turn || e.name === "AbortError") return;
      this.done();
      toast(e.message);
    }
  }

  shape(buffer) {
    const x = buffer.getChannelData(0), n = 600, size = x.length / n, out = [];
    for (let i = 0; i < n; i++) {
      let s = 0; const a = Math.floor(i * size), b = Math.floor((i + 1) * size);
      for (let k = a; k < b; k++) s += x[k] * x[k];
      out.push(height(Math.sqrt(s / Math.max(1, b - a))));
    }
    return out;
  }

  ready() {
    show("work", false); show("clip-start", false); show("frame"); show("video"); show("view", false); show("deck");
    const fit = () => $("frame").style.setProperty("--shape", this.video.videoWidth / this.video.videoHeight || 16 / 9);
    this.video.onloadedmetadata = fit; fit();
    if (!this.video.src) this.video.src = `/api/clips/${this.clip.id}/video`;
    this.video.onended = () => this.pause();
    this.names = new Map(this.clip.people.map((p, i) => [p.id, `Person ${i + 1}`]));
    const n = this.clip.people.length, lag = Math.abs(this.clip.lag_ms);
    facts([["People found", String(n)], lag ? ["Sound and picture were out of step by", `${lag} ms, corrected`] : null]);
    $("caption").textContent = "Click a face";
    this.draw();
  }

  // -- playing ------------------------------------------------------------------------
  get playing() { return !!this.nodes; }
  toggle() { if (this.sounds) this.playing ? this.pause() : this.play(); }
  async play() {
    if (!this.sounds || this.playing) return;
    await this.context.resume();
    let at = this.video.currentTime;
    if (at > this.length - 0.1) { at = 0; this.video.currentTime = 0; }
    this.nodes = new Map();
    const start = this.context.currentTime + 0.05;
    for (const [n, buffer] of this.sounds) {
      const node = this.context.createBufferSource(), gain = this.context.createGain();
      node.buffer = buffer; node.connect(gain).connect(this.context.destination);
      gain.gain.value = this.loud(n); node.start(start, at);
      this.nodes.set(n, { node, gain });
    }
    this.zero = start - at;
    document.body.classList.add("playing"); $("play").setAttribute("aria-label", "Pause");
    await this.video.play().catch(() => {});
  }
  pause() {
    this.video.pause();
    for (const { node } of this.nodes?.values() ?? []) { try { node.stop(); } catch { /* not started */ } }
    this.nodes = null;
    document.body.classList.remove("playing"); $("play").setAttribute("aria-label", "Play");
  }
  seek(t) { const on = this.playing; this.pause(); this.video.currentTime = Math.min(t, this.length - 0.05); if (on) this.play(); }
  loud(n) { return this.chosen === 0 ? +(n === 0) : n === this.chosen ? 1 : n === 0 ? this.level * 0.7 : 0; }
  mix(v) { this.level = v; this.fade(); }
  fade() { for (const [n, { gain }] of this.nodes ?? []) gain.gain.setTargetAtTime(this.loud(n), this.context.currentTime, 0.02); }
  pick(n) {
    if (!this.sounds) return;
    this.chosen = n === this.chosen ? 0 : n;
    $("caption").textContent = this.chosen ? `Only ${this.names.get(this.chosen)}` : "Everyone";
    this.fade();
    if (this.chosen && !this.playing) this.play();
  }

  draw() {
    cancelAnimationFrame(this.frame);
    if (!this.clip || !this.sounds) return;
    const heard = this.playing ? this.context.currentTime - this.zero : this.video.currentTime;
    if (this.playing && !this.video.seeking && this.video.readyState > 2) {      // the sound leads; nudge the picture to it
      const off = this.video.currentTime - heard;
      if (Math.abs(off) > 0.25) this.video.currentTime = heard;
      else this.video.playbackRate = Math.abs(off) > 0.02 ? 1 - Math.max(-0.08, Math.min(0.08, off)) : 1;
    }
    const row = this.clip.faces[Math.min(this.clip.faces.length - 1, Math.floor(this.video.currentTime * this.clip.fps))] ?? [];
    const quiet = new Map(this.clip.people.map((p) => [p.id, !p.talks]));
    drawFaces(row.filter(([id]) => this.names.has(id)).map(([id, ...box]) => ({ id, box, label: this.names.get(id), quiet: quiet.get(id) })),
      this.chosen, false, (id) => this.pick(id));
    drawWho(this.clip.people.map((p) => ({ id: p.id, label: this.names.get(p.id) + (p.talks ? "" : ", quiet") })), this.chosen, (id) => id ? this.pick(id) : this.pick(this.chosen || 0));
    const at = Math.min(1, Math.max(0, heard / this.length));
    if (document.activeElement !== $("seek") || this.playing) $("seek").value = at * 1000;
    drawField(this.shapes.get(0), this.chosen ? this.shapes.get(this.chosen) : null, at);
    this.frame = requestAnimationFrame(() => this.draw());
  }
}
