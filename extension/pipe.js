// A hidden frame in the call's page. It only carries messages between meet.js and the app on this computer:
// the call's own page is not allowed to talk to the app, and should not be.
addEventListener("message", ({ ports: [port] }) => {
  if (!port) return;
  const ws = new WebSocket("ws://localhost:7860/api/live");
  ws.binaryType = "arraybuffer";
  ws.onopen = () => port.postMessage({ type: "open" });
  ws.onclose = () => port.postMessage({ type: "closed" });
  ws.onmessage = ({ data }) => typeof data === "string" ? port.postMessage(JSON.parse(data)) : port.postMessage(data, [data]);
  port.onmessage = ({ data }) => {
    if (data === "end") return ws.close();
    if (ws.readyState !== 1) return;
    if (!(data instanceof ArrayBuffer)) ws.send(JSON.stringify(data));
    else if (new Uint8Array(data, 0, 1)[0] !== 1 || ws.bufferedAmount < 2_000_000) ws.send(data);       // pictures may be skipped, sound not
  };
}, { once: true });
