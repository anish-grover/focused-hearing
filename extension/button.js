// The button: hands the tab you are on to the Focused Hearing app on this computer.
// Nothing is recorded or sent here. The app's own page captures the tab, with an id that works once and only in that page.
const APP = "http://localhost:7860/";

const help = (why) => chrome.tabs.create({ url: chrome.runtime.getURL(`help.html#${why}`) });

/** Runs in the app's page: true once it can take a tab, false if this is not the app or it is too old. */
async function ready() {
  for (let i = 0; i < 100 && !document.body?.dataset.ready; i++) await new Promise((r) => setTimeout(r, 100));
  if (document.body?.dataset.takesTab !== "1") return false;
  postMessage({ type: "focused-hearing-free" }, location.origin);                  // let go of the tab it is on now
  return true;
}

/** Runs in the app's page: passes the id on, and waits until the page has the tab or has given up. */
async function take(id) {
  delete document.body.dataset.tab;
  postMessage({ type: "focused-hearing-tab", id }, location.origin);
  for (let i = 0; i < 60 && !document.body.dataset.tab; i++) await new Promise((r) => setTimeout(r, 50));
}

async function loaded(tab) {
  for (let i = 0; i < 100; i++) {
    if ((await chrome.tabs.get(tab)).status === "complete") return;
    await new Promise((r) => setTimeout(r, 100));
  }
}

async function listen(tab) {
  if (tab.url?.startsWith(APP)) return;                                            // already in the app
  const about = await fetch(`${APP}api/about`, { signal: AbortSignal.timeout(3000) }).then((r) => r.json()).catch(() => null);
  if (!about?.version) return help("start");
  if (!/^(https?|file):/.test(tab.url ?? "")) return help("page");                 // Chrome's own pages cannot be captured
  const [old] = await chrome.tabs.query({ url: `${new URL(APP).protocol}//localhost/*` }).then((all) => all.filter((t) => t.url.startsWith(APP)));
  const app = old ?? await chrome.tabs.create({ url: `${APP}#screen`, index: tab.index + 1, active: false });
  await loaded(app.id);
  const target = { tabId: app.id };
  const [{ result: fits }] = await chrome.scripting.executeScript({ target, func: ready });
  if (!fits) return help("old");
  let id;
  for (let i = 0; !id; i++) {
    try { id = await chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id, consumerTabId: app.id }); }
    catch (e) {
      const busy = /active stream/i.test(e.message);                               // the last capture takes a moment to end
      if (!busy || i > 20) return help(busy ? "busy" : "page");
      await new Promise((r) => setTimeout(r, 100));
    }
  }
  await chrome.scripting.executeScript({ target, func: take, args: [id] });
  await chrome.windows.update(app.windowId, { focused: true });
  for (let i = 0; i < 2; i++) {                                                    // Chrome brings a tab forward when its capture starts
    await chrome.tabs.update(app.id, { active: true });
    await new Promise((r) => setTimeout(r, 300));
    if ((await chrome.tabs.get(app.id)).active) break;
  }
}

chrome.action.onClicked.addListener((tab) => listen(tab).catch((e) => { console.error(e); help("other"); }));
