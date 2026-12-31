// Shared by every mode: the start screen, the faces drawn over the picture, the people panel and the sound under it.
import { Clips } from "./clips.js";
import { Live } from "./live.js";
import { Screen } from "./screen.js";
import { Words } from "./words.js";

export const $ = (id) => document.getElementById(id);
export const show = (id, on = true) => { $(id).hidden = !on; };

let hideToast;
export function toast(text, seconds = 6) {
  $("toast").textContent = text;
  show("toast");
  clearTimeout(hideToast);
  hideToast = setTimeout(() => show("toast", false), seconds * 1000);
}

/** Buttons over faces. list: [{id, box:[l,t,r,b], label, quiet}] with positions from 0 to 1. chosen: the numbers being heard. */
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
    const [l, t, r, b] = f.box, on = chosen.includes(f.id);
    el.style.cssText = `left:${l * 100}%;top:${t * 100}%;width:${(r - l) * 100}%;height:${(b - t) * 100}%`;
    el.classList.toggle("on", on && !waiting);
    el.classList.toggle("wait", on && waiting);
    el.classList.toggle("quiet", !!f.quiet);
    if (el.firstChild.textContent !== f.label) el.firstChild.textContent = f.label;
    el.setAttribute("aria-label", `Hear only ${f.label}`);
    el.setAttribute("aria-pressed", on);
  }
}

/** Names people were given on this page, by mode and number. They stay in this page only. */
const given = new Map();
export const nameOf = (id) => given.get(`${mode}${id}`) ?? `Person ${id}`;
export function forgetNames() { for (const k of [...given.keys()]) if (k.startsWith(mode)) given.delete(k); }

/** The people panel. list: [{id, note, off}]. o: { on: [ids heard], only(id), also(id) or null, volume(id, 0 to 1), level(id), save(id) or null } */
export function drawPeople(list, o) {
  const row = $("who"), key = JSON.stringify([list, o.on, !!o.also, !!o.save, list.map((p) => nameOf(p.id))]);
  $("everyone").setAttribute("aria-pressed", !o.on.length);
  show("room-row", o.on.length > 0);
  if (row.dataset.key === key || row.querySelector("input.name")) return;            // not while a name is being typed
  const old = row.contains(document.activeElement) ? document.activeElement.dataset.key : null;
  row.dataset.key = key;
  const make = (tag, className, text, id) => { const e = document.createElement(tag); e.className = className; e.textContent = text; e.dataset.key = `${className}${id}`; return e; };
  row.replaceChildren(...list.map((p) => {
    const li = make("li", "person", "", p.id), on = o.on.includes(p.id), hear = make("button", "hear", nameOf(p.id), p.id);
    li.classList.toggle("on", on); li.classList.toggle("off", !!p.off);
    if (p.note) { const n = document.createElement("small"); n.textContent = p.note; hear.append(n); }
    hear.dataset.id = p.id; hear.setAttribute("aria-pressed", on); hear.setAttribute("aria-label", `Hear only ${nameOf(p.id)}`);
    hear.addEventListener("click", () => o.only(p.id));
    li.append(hear);
    if (o.on.length && o.also && (!on || o.on.length > 1)) {
      const b = make("button", "tool", on ? "Remove" : "Also hear", p.id);
      b.setAttribute("aria-label", on ? `Stop hearing ${nameOf(p.id)}` : `Also hear ${nameOf(p.id)}`);
      b.addEventListener("click", () => o.also(p.id));
      li.append(b);
    }
    if (on || !o.on.length) {
      const extra = make("div", "extra", "", p.id), rename = make("button", "tool", "Rename", p.id);
      if (on) {
        const label = document.createElement("label"), v = document.createElement("input");
        Object.assign(v, { type: "range", min: 0, max: 150, value: Math.round(o.level(p.id) * 100) });
        v.dataset.key = `volume${p.id}`; v.setAttribute("aria-label", `Volume of ${nameOf(p.id)}`);
        v.addEventListener("input", () => o.volume(p.id, v.value / 100));
        label.append("Volume", v); extra.append(label);
      }
      rename.addEventListener("click", () => {
        const box = make("input", "name", "", p.id);
        Object.assign(box, { value: nameOf(p.id), maxLength: 30 }); box.setAttribute("aria-label", "Name");
        let done = false;
        const end = (keep) => {
          if (done) return;
          done = true;
          const name = box.value.trim();
          if (keep) name && name !== `Person ${p.id}` ? given.set(`${mode}${p.id}`, name) : given.delete(`${mode}${p.id}`);
          box.remove(); row.dataset.key = "";
        };
        box.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") end(true); else if (e.key === "Escape") end(false); });
        box.addEventListener("blur", () => end(true));
        li.replaceChildren(box); box.focus(); box.select();
      });
      extra.append(rename);
      if (o.save) { const s = make("a", "tool", "Save voice", p.id); s.href = o.save(p.id); s.download = `${nameOf(p.id)}.wav`; extra.append(s); }
      li.append(extra);
    }
    return li;
  }));
  if (old) row.querySelector(`[data-key="${old}"]`)?.focus();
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
let mode = "home";
export const words = new Words();
export const about = await fetch("/api/about").then((r) => r.json()).catch(() => ({}));

function open(next) {
  if (next === mode && document.body.dataset.ready) return;
  modes[mode]?.leave();
  words.stop();
  mode = next;
  document.body.dataset.mode = next;
  document.body.dataset.ready = "1";
  for (const m of Object.keys(modes)) $(`tab-${m}`).setAttribute("aria-selected", m === next);
  for (const id of ["frame", "clip-start", "live-start", "screen-start", "work", "deck", "panel", "view", "held", "full", "advice"]) show(id, false);
  show("video");
  $("faces").replaceChildren(); $("who").dataset.key = ""; $("caption").textContent = ""; facts([]);
  modes[next]?.enter(about);
}
for (const m of Object.keys(modes)) $(`tab-${m}`).addEventListener("click", () => open(m));
for (const b of document.querySelectorAll("[data-open]")) b.addEventListener("click", () => open(b.dataset.open));
$("home").addEventListener("click", () => open("home"));
$("everyone").addEventListener("click", () => modes[mode]?.pick(0));
new MutationObserver(() => document.body.toggleAttribute("data-listening", !$("deck").hidden)).observe($("deck"), { attributes: true, attributeFilter: ["hidden"] });
addEventListener("keydown", (e) => {
  if (mode === "home" || e.target.matches("input,select,textarea") && e.key !== "Escape") return;
  if (e.key === "Escape" || e.key === "0") modes[mode].pick(0);
  else if (e.key === "f" && mode === "screen" && !e.metaKey && !e.ctrlKey && !$("full").hidden) modes.screen.full();
  else if (/^[1-9]$/.test(e.key) && !e.metaKey && !e.ctrlKey && !e.altKey) $("who").querySelectorAll(".hear")[e.key - 1]?.click();
  else if (e.key === " " && mode === "clip" && !e.target.matches("button,label,a,summary")) { e.preventDefault(); modes.clip.toggle(); }
});
$("room").addEventListener("input", () => modes[mode]?.mix($("room").value / 100));
$("done").addEventListener("click", () => modes[mode]?.done());

async function health() {
  const a = await fetch("/api/about").then((r) => r.json()).catch(() => null);
  $("health").textContent = !a ? "The app has stopped. Start it again in the terminal."
    : a.models === "failed" ? "The lip model could not be loaded" : a.models === "ready" ? "" : "Loading the lip model…";
  if (a?.models === "failed") $("health").title = a.error;
  setTimeout(health, a?.models === "ready" ? 15000 : 1500);
}
health();
show("tab-screen", !about.phone);
for (const b of document.querySelectorAll("[data-open=screen]")) b.disabled = !!about.phone || !Screen.possible();
open(location.hash.startsWith("#live") ? "live" : location.hash === "#screen" && !about.phone ? "screen" : location.hash === "#clip" ? "clip" : "home");
