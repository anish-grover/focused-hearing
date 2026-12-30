// Shared by both modes: the tabs, the faces drawn over the picture, and the sound field under it.
import { Clips } from "./clips.js";
import { Live } from "./live.js";
import { Screen } from "./screen.js";

export const $ = (id) => document.getElementById(id);
export const show = (id, on = true) => { $(id).hidden = !on; };

let hideToast;
export function toast(text, seconds = 6) {
  $("toast").textContent = text;
  show("toast");
  clearTimeout(hideToast);
  hideToast = setTimeout(() => show("toast", false), seconds * 1000);
}

/** Buttons over faces. list: [{id, box:[l,t,r,b], label, quiet}] with positions from 0 to 1. */
export function drawFaces(list, chosen, waiting, pick) {
  const layer = $("faces"), here = new Set(list.map((f) => String(f.id)));
  for (const el of [...layer.children]) if (!here.has(el.dataset.id)) el.remove();
  for (const f of list) {
    let el = layer.querySelector(`[data-id="${f.id}"]`);
    if (!el) {
      el = document.createElement("button");
      el.className = "face";
      el.dataset.id = f.id;
      el.append(document.createElement("b"));
      el.addEventListener("click", () => el.pick(f.id));
      layer.append(el);
    }
    el.pick = pick;
    const [l, t, r, b] = f.box, on = f.id === chosen;
    el.style.cssText = `left:${l * 100}%;top:${t * 100}%;width:${(r - l) * 100}%;height:${(b - t) * 100}%`;
    el.classList.toggle("on", on && !waiting);
    el.classList.toggle("wait", on && waiting);
    el.classList.toggle("quiet", !!f.quiet);
    if (el.firstChild.textContent !== f.label) el.firstChild.textContent = f.label;
    el.setAttribute("aria-label", `Hear only ${f.label}`);
    el.setAttribute("aria-pressed", on);
  }
}

/** The row of choices: everyone, then each person or voice. */
export function drawWho(options, chosen, pick) {
  const row = $("who"), key = JSON.stringify([options, chosen]);
  if (row.dataset.key === key) return;
  const focused = row.contains(document.activeElement) ? document.activeElement.dataset.id : null;
  row.dataset.key = key;
  row.replaceChildren(...[{ id: 0, label: "Everyone" }, ...options].map((o) => {
    const b = document.createElement("button");
    b.textContent = o.label;
    b.dataset.id = o.id;
    b.disabled = !!o.off;
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", o.id === chosen);
    if (!o.id) b.dataset.all = "";
    b.addEventListener("click", () => pick(o.id));
    return b;
  }));
  if (focused !== null) row.querySelector(`[data-id="${focused}"]`)?.focus();
}

export function facts(rows) {
  $("facts").replaceChildren(...rows.filter(Boolean).map(([k, v]) => {
    const d = document.createElement("div"), a = document.createElement("dt"), b = document.createElement("dd");
    a.textContent = k; b.textContent = v; d.append(a, b);
    return d;
  }));
}

/** Pins standing in a row: gray for the room, violet for the chosen voice. at: playhead from 0 to 1, or null. */
export function drawField(room, voice, at) {
  const c = $("field"), dpr = devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
  if (!w) return;
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = w * dpr; c.height = h * dpr; }
  const g = c.getContext("2d"), step = 6, n = Math.floor(w / step), tall = h - 4;
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  const top = (list, i) => {
    if (!list?.length) return 0;
    const a = Math.floor((i / n) * list.length), b = Math.max(a + 1, Math.floor(((i + 1) / n) * list.length));
    let m = 0;
    for (let k = a; k < b; k++) m = Math.max(m, list[k] || 0);
    return m;
  };
  for (let i = 0; i < n; i++) {
    const past = at === null || i / n <= at, r = Math.min(1, top(room, i)), v = Math.min(1, top(voice, i));
    g.fillStyle = voice ? "#dddbe4" : past ? "#0e0e12" : "#c9c7d2";
    g.beginPath(); g.roundRect(i * step, h - 2 - Math.max(4, r * tall), 4, Math.max(4, r * tall), 2); g.fill();
    if (voice && v > 0.03) {
      g.fillStyle = past ? "#5a14d6" : "#b79bf0";
      g.beginPath(); g.roundRect(i * step, h - 2 - Math.max(4, v * tall), 4, Math.max(4, v * tall), 2); g.fill();
    }
  }
}
/** Loudness as a height from 0 to 1, on a scale close to how we hear it. */
export const height = (rms) => Math.max(0, Math.min(1, (20 * Math.log10(rms + 1e-6) + 58) / 46));

const modes = { clip: new Clips(), live: new Live(), screen: new Screen() };
let mode = "clip";
export const about = await fetch("/api/about").then((r) => r.json()).catch(() => ({}));

function open(next) {
  if (next === mode && document.body.dataset.ready) return;
  modes[mode].leave();
  mode = next;
  document.body.dataset.mode = next;
  document.body.dataset.ready = "1";
  for (const m of Object.keys(modes)) $(`tab-${m}`).setAttribute("aria-selected", m === next);
  for (const id of ["frame", "clip-start", "live-start", "screen-start", "work", "deck", "view", "held", "full"]) show(id, false);
  show("video");
  $("faces").replaceChildren(); $("who").dataset.key = ""; $("caption").textContent = ""; facts([]);
  modes[next].enter(about);
}
for (const m of Object.keys(modes)) $(`tab-${m}`).addEventListener("click", () => open(m));
addEventListener("keydown", (e) => {
  if (e.target.matches("input[type=range],select,textarea") && e.key !== "Escape") return;
  if (e.key === "Escape") modes[mode].pick(0);
  else if (e.key === "f" && mode === "screen" && !e.metaKey && !e.ctrlKey && !$("full").hidden) modes.screen.full();
  else if (/^[0-9]$/.test(e.key)) $("who").children[+e.key]?.click();
  else if (e.key === " " && mode === "clip" && !e.target.matches("button,label,a")) { e.preventDefault(); modes.clip.toggle(); }
});
$("room").addEventListener("input", () => modes[mode].mix($("room").value / 100));
$("done").addEventListener("click", () => modes[mode].done());

async function health() {
  const a = await fetch("/api/about").then((r) => r.json()).catch(() => null);
  $("health").textContent = !a ? "The app has stopped. Start it again in the terminal."
    : a.models === "failed" ? "The lip model could not be loaded" : a.models === "ready" ? "" : "Loading the lip model…";
  if (a?.models === "failed") $("health").title = a.error;
  setTimeout(health, a?.models === "ready" ? 15000 : 1500);
}
health();
show("tab-screen", !about.phone);
open(location.hash.startsWith("#live") ? "live" : location.hash === "#screen" && !about.phone ? "screen" : "clip");
