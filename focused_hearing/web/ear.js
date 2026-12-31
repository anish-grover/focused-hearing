// The fast loop in the browser. Runs on the browser's sound thread at 16 kHz and never waits for anything:
// if the voice for a moment has not arrived, that moment plays the room (or silence, in the preview).
const N = 16000 * 8, HOP = 160;

class Ear extends AudioWorkletProcessor {
  constructor({ processorOptions: o }) {
    super();
    this.preview = o.preview;
    this.screen = !!o.screen; this.voiced = 0;                    // screen: the room is just as late as the voice, to match the picture
    this.delay = this.first = Math.round(o.delay * 16000);
    this.other = new Float32Array(N); this.also = new Uint8Array(N); this.gain = [1, 1];       // a second person
    this.rooms = new Float32Array(N); this.voices = new Float32Array(N); this.have = new Uint8Array(N);
    this.at = 0; this.want = this.focus = 0; this.room = 0; this.volume = 1;
    this.up = new Float32Array(1600); this.back = new Float32Array(1600); this.n = 0; this.step = new Float32Array(HOP); this.k = 0;
    this.late = this.recent = 0; this.model = null; this.live = true;
    this.port.onmessage = ({ data: m }) => {
      if (m.type === "model") { this.model = m.port; this.model.onmessage = ({ data }) => this.add(data.at, data.voice); }
      else if (m.type === "voice") this.add(m.at, m.voice, m.second);
      else if (m.type === "gain") this.gain = m.gain;
      else if (m.type === "one") this.also.fill(0);
      else if (m.type === "want") this.want = m.on ? 1 : 0;
      else if (m.type === "mix") { this.room = m.room; this.volume = m.volume; }
      else if (m.type === "end") this.live = false;
    };
  }
  add(at, voice, second) {
    const [x, have] = second ? [this.other, this.also] : [this.voices, this.have];
    for (let i = 0; i < voice.length; i++) {
      const p = at + i;
      if (p > this.at - N / 2 && p >= 0) { x[p % N] = voice[i]; have[p % N] = 1; }
    }
  }
  process([input], [output]) {
    const x = input[0], x2 = input[1], n = output[0].length;
    let missed = 0;
    for (let i = 0; i < n; i++) {
      const p = this.at % N, s = x ? (x2 ? (x[i] + x2[i]) / 2 : x[i]) : 0;
      this.rooms[p] = s; this.have[(p + N / 2) % N] = this.also[(p + N / 2) % N] = 0;
      this.step[this.k++] = s;
      if (this.k === HOP) {
        if (this.model && (this.want || this.focus)) this.model.postMessage({ at: this.at + 1 - HOP, chunk: this.step.slice() });
        this.k = 0;
      }
      const q = this.at - this.delay, d = ((q % N) + N) % N, got = q >= 0 && this.have[d];
      if (this.focus && !got) missed++;
      const voice = got ? this.voices[d] * this.gain[0] + (this.also[d] ? this.other[d] * this.gain[1] : 0) : this.preview || q < 0 ? 0 : this.rooms[d];
      this.focus = Math.max(0, Math.min(1, this.focus + (this.want ? 1 : -1) / 480));          // 30 ms fade
      let y;
      if (this.screen) {                                          // no voice for this moment: the room, never silence
        const soon = got && this.have[(d + 480) % N];
        this.voiced = Math.max(0, Math.min(1, this.voiced + (soon ? 1 : -1) / 480));
        const only = this.voiced * this.focus;
        y = (voice * only + this.rooms[d] * (1 - only + only * this.room)) * this.volume;
      } else y = ((voice + (got || this.preview ? this.rooms[d] * this.room : 0)) * this.focus + s * (1 - this.focus)) * this.volume;
      const a = Math.abs(y);
      if (a > 0.89) y = Math.sign(y) * (0.89 + 0.11 * Math.tanh((a - 0.89) / 0.11));
      for (const c of output) c[i] = y;
      this.up[this.n] = s; this.back[this.n] = got && this.focus ? this.voices[d] : 0;
      this.at++;
      if (++this.n === 1600) {
        this.port.postMessage({ at: this.at - 1600, room: this.up.slice(), played: this.back.slice(), focus: this.focus, late: this.late, delay: this.delay / 16 });
        this.n = 0;
      }
    }
    if (missed && !this.preview && this.focus === 1) {
      this.late++;
      if (++this.recent > 3 && this.delay < 1920) { this.delay += HOP; this.recent = 0; }       // slow phone: wait a little longer
    }
    return this.live;
  }
}
registerProcessor("ear", Ear);
