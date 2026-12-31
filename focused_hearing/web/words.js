// Captions for what you hear, made by the browser on this computer. Only offered when the browser can do that without
// sending the sound anywhere: that is asked for with `processLocally`, and without it there are no captions.
import { $, show, toast } from "./app.js";

const Recognition = globalThis.SpeechRecognition ?? globalThis.webkitSpeechRecognition;

export class Words {
  constructor() { $("words").addEventListener("change", () => $("words").checked ? this.start() : this.stop()); }

  /** source: a mode with a `node` that plays the sound, or null. */
  async offer(source) {
    this.source = source;
    show("words-row", false);
    if (!source || !Recognition?.available) return;
    this.want = { langs: [navigator.language], processLocally: true };
    this.state = await Recognition.available(this.want).catch(() => "unavailable");
    if (this.source === source) show("words-row", ["available", "downloadable", "downloading"].includes(this.state));
  }

  async start() {
    const source = this.source;
    try {
      if (this.state !== "available") {
        $("subtitles").textContent = "Getting ready…"; show("subtitles");
        if (!await Recognition.install(this.want)) throw new Error("The browser could not fetch captions for your language.");
        this.state = "available";
      }
      if (!source?.node || source !== this.source || !$("words").checked) return;
      this.tap = source.context.createMediaStreamDestination();
      source.node.connect(this.tap);
      const r = this.listener = new Recognition();
      Object.assign(r, { continuous: true, interimResults: true, lang: this.want.langs[0], processLocally: true });
      r.onresult = (e) => { $("subtitles").textContent = [...e.results].slice(-2).map((x) => x[0].transcript).join(" ").slice(-140); };
      r.onend = () => { if (this.listener === r) try { r.start(this.tap.stream.getAudioTracks()[0]); } catch { this.stop(); } };
      r.onerror = (e) => { if (!["no-speech", "aborted"].includes(e.error)) { this.stop(); toast("Captions stopped: the browser could not make them."); } };
      $("subtitles").textContent = ""; show("subtitles");
      r.start(this.tap.stream.getAudioTracks()[0]);
    } catch (e) { this.stop(); toast(e.message); }
  }

  stop() {
    const r = this.listener;
    this.listener = null;
    try { r?.abort(); if (this.tap) this.source?.node?.disconnect(this.tap); } catch { /* already gone */ }
    this.tap = null; $("words").checked = false; $("subtitles").textContent = ""; show("subtitles", false);
  }
}
