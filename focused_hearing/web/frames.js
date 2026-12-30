// Turns a shared tab's pictures into JPEGs, away from the page. It keeps going while the page is out of sight,
// so you can go back to the tab you are listening to.
const WIDEST = 1920, GAP = 30;                                                   // about 30 pictures a second

onmessage = async ({ data: { pictures } }) => {
  const reader = pictures.getReader(), canvas = new OffscreenCanvas(16, 16), g = canvas.getContext("2d", { alpha: false });
  let making = 0, last = -1e9, early = Infinity;
  for (;;) {
    const { value: frame, done } = await reader.read();
    if (done) return postMessage({ type: "end" });
    // The picture's own clock is steady; its arrival is not. The earliest arrival ties the two clocks together.
    const now = performance.timeOrigin + performance.now(), own = frame.timestamp / 1000;
    early = Math.min(early + 0.01, now - own);
    if (own - last < GAP || making > 2) { frame.close(); continue; }
    last = own;
    const scale = Math.min(1, WIDEST / frame.displayWidth), w = Math.round(frame.displayWidth * scale), h = Math.round(frame.displayHeight * scale);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    g.drawImage(frame, 0, 0, w, h);
    frame.close();
    making++;
    canvas.convertToBlob({ type: "image/jpeg", quality: 0.88 })
      .then((b) => b.arrayBuffer()).then((jpeg) => postMessage({ type: "picture", taken: own + early, w, h, jpeg }, [jpeg]))
      .catch(() => {}).finally(() => making--);
  }
};
