// The call's sound. Adds up the call's streams, sends them out in pieces, and plays the chosen voice `delay` seconds late.
// A moment without a voice plays the call as it was, just as late: never silence.
const N = 16000 * 8;

class CallEar extends AudioWorkletProcessor {
  constructor({ processorOptions: o }) {
    super();
    this.delay = Math.round(o.delay * 16000);
    this.rooms = new Float32Array(N); this.voices = new Float32Array(N); this.have = new Uint8Array(N);
    this.parts = Array.from({ length: o.inputs }, () => new Float32Array(1600));
    this.up = new Float32Array(1600); this.at = this.n = 0;
    this.want = this.focus = this.voiced = this.room = 0; this.live = true;
    this.port.onmessage = ({ data: m }) => {
      if (m.type === "voice") for (let i = 0; i < m.voice.length; i++) {
        const p = m.at + i;
        if (p > this.at - N / 2 && p >= 0) { this.voices[p % N] = m.voice[i]; this.have[p % N] = 1; }
      }
      else if (m.type === "want") this.want = m.on ? 1 : 0;
      else if (m.type === "room") this.room = m.room;
      else if (m.type === "end") this.live = false;
    };
  }
  process(inputs, [output]) {
    for (let i = 0; i < output[0].length; i++) {
      let s = 0;
      for (let k = 0; k < inputs.length; k++) {
        const c = inputs[k], x = c.length ? (c.length > 1 ? (c[0][i] + c[1][i]) / 2 : c[0][i]) : 0;
        this.parts[k][this.n] = x; s += x;
      }
      const p = this.at % N, d = (((this.at - this.delay) % N) + N) % N;
      this.rooms[p] = this.up[this.n] = s; this.have[(p + N / 2) % N] = 0;
      this.focus = Math.max(0, Math.min(1, this.focus + (this.want ? 1 : -1) / 480));            // 30 ms fades
      this.voiced = Math.max(0, Math.min(1, this.voiced + (this.have[d] && this.have[(d + 480) % N] ? 1 : -1) / 480));
      let y = (this.voices[d] * this.voiced + this.rooms[d] * (1 - this.voiced + this.voiced * this.room)) * this.focus;
      const a = Math.abs(y);
      if (a > 0.89) y = Math.sign(y) * (0.89 + 0.11 * Math.tanh((a - 0.89) / 0.11));
      for (const c of output) c[i] = y;
      this.at++;
      if (++this.n === 1600) {
        const parts = [];
        this.parts.forEach((x, k) => { if (inputs[k].length) parts.push([k, x.slice()]); });
        this.port.postMessage({ at: this.at - 1600, room: this.up.slice(), parts });
        this.n = 0;
      }
    }
    return this.live;
  }
}
registerProcessor("call-ear", CallEar);
