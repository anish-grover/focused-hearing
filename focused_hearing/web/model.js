// Runs the trained live model away from the page and the sound thread. Two of these run: one follows the voice
// every 10 ms, the other learns voices, so learning never holds up following.
import * as ort from "/runtime/ort.wasm.min.mjs";

ort.env.wasm.numThreads = 1;
ort.env.wasm.wasmPaths = "/runtime/";
const tensor = (x, shape) => new ort.Tensor("float32", x, shape);
let session, info, memory, state, busy = false, queue = [], port, spent = [];

onmessage = async ({ data: m }) => {
  try {
    if (m.type === "load") {
      info = await (await fetch("/api/follower/follower.json")).json();
      const file = await (await fetch(`/api/follower/${m.role}.onnx`)).arrayBuffer();
      session = await ort.InferenceSession.create(file, { executionProviders: ["wasm"] });
      if (m.role === "learn") await session.run({ voice: tensor(new Float32Array(32000), [1, 32000]) });
      state = new Float32Array(info.state);
      if (m.port) { port = m.port; port.onmessage = ({ data }) => { queue.push(data); follow(); }; }
      postMessage({ type: "loaded" });
    } else if (m.type === "learn") {
      const got = (await session.run({ voice: tensor(m.voice, [1, m.voice.length]) })).memory;
      postMessage({ type: "memory", data: got.data, dims: got.dims, fresh: m.fresh });
    } else if (m.type === "memory") {
      memory = tensor(m.data, m.dims);
      if (m.fresh) state = new Float32Array(info.state);
      postMessage({ type: "ready" });
    }
  } catch (e) { postMessage({ type: "error", text: String(e?.message ?? e).slice(0, 200) }); }
};

async function follow() {
  if (busy || !memory) { if (!memory) queue = []; return; }
  busy = true;
  while (queue.length) {
    if (queue.length > 8) queue.splice(0, queue.length - 2);                 // too far behind: catch up
    const { at, chunk } = queue.shift(), begin = performance.now();
    try {
      const out = await session.run({ chunk: tensor(chunk, [1, 160]), memory, state: tensor(state, [1, info.state]) });
      state = out.next.data;
      port.postMessage({ at: at - 160, voice: out.voice.data });              // the model runs 10 ms behind
    } catch { state = new Float32Array(info.state); }
    spent.push(performance.now() - begin);
    if (spent.length === 100) {
      spent.sort((a, b) => a - b);
      postMessage({ type: "speed", typical: spent[50], worst: spent[98] });
      spent = [];
    }
  }
  busy = false;
}
