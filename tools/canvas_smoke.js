// Headless smoke test: drives the value-chain canvas through round playback,
// map/globe mode switches, and globe dragging using the real last-run payload.
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..");

// Usage: node tools/canvas_smoke.js [payload.json]
// Defaults to the newest world-session timestep under outputs/sessions/.
function loadPayload() {
  const argPath = process.argv[2];
  if (argPath) return JSON.parse(fs.readFileSync(argPath, "utf8"));
  const sessionsDir = path.join(ROOT, "outputs", "sessions");
  const candidates = [];
  if (fs.existsSync(sessionsDir)) {
    for (const session of fs.readdirSync(sessionsDir)) {
      const dir = path.join(sessionsDir, session);
      for (const file of fs.readdirSync(dir)) {
        if (/^t\d+\.json$/.test(file)) {
          const full = path.join(dir, file);
          candidates.push({full, mtime: fs.statSync(full).mtimeMs});
        }
      }
    }
  }
  if (!candidates.length) {
    console.error("No payload found. Run a multi-company simulation first or pass a payload path.");
    process.exit(1);
  }
  candidates.sort((a, b) => b.mtime - a.mtime);
  console.log("payload:", candidates[0].full);
  return JSON.parse(fs.readFileSync(candidates[0].full, "utf8"));
}
const payload = loadPayload();

// ---- DOM/browser stubs ----
const listeners = {canvas: {}, window: {}};
const rafQueue = [];
const ctxCalls = {count: 0};
const ctx = new Proxy({}, {
  get(target, prop) {
    if (prop === "measureText") return () => ({width: 60});
    if (prop === "createRadialGradient" || prop === "createLinearGradient") {
      return () => ({addColorStop: () => {}});
    }
    if (typeof prop === "string") {
      return (...args) => {
        ctxCalls.count += 1;
        for (const value of args) {
          if (typeof value === "number" && !Number.isFinite(value)) {
            throw new Error(`NaN/Infinity fed to ctx.${prop}(${args.join(",")})`);
          }
        }
      };
    }
    return undefined;
  },
  set() { return true; },
});
const canvas = {
  width: 1200, height: 620,
  getContext: () => ctx,
  getBoundingClientRect: () => ({left: 0, top: 0, width: 1200, height: 620}),
  addEventListener: (name, fn) => { listeners.canvas[name] = fn; },
};
function el() {
  return {
    innerHTML: "", textContent: "", style: {},
    querySelectorAll: () => [],
    closest: () => null,
  };
}
global.window = {
  addEventListener: (name, fn) => { listeners.window[name] = fn; },
  setTimeout: (fn, ms) => setTimeout(fn, 0),
  clearTimeout: (id) => clearTimeout(id),
  setInterval: () => 0,
  clearInterval: () => {},
  devicePixelRatio: 1,
};
global.document = {createElement: el};
let rafCb = null;
global.requestAnimationFrame = (cb) => { rafCb = cb; };
let clock = 0;
global.performance = {now: () => clock};

// ---- load the real scripts ----
eval(fs.readFileSync(path.join(ROOT, "app/web/value_chain_adapter.js"), "utf8"));
eval(fs.readFileSync(path.join(ROOT, "app/web/value_chain_canvas.js"), "utf8"));

const data = window.EpersonaValueChainAdapter.build(payload);
console.log(`adapter: ${data.nodes.length} nodes, ${data.edges.length} edges, ${data.rounds.length} rounds`);

const view = window.EpersonaValueChainCanvas.create({
  canvas, empty: el(), detail: el(), overview: el(), scenarioDetail: el(),
  summary: el(), scenarioBar: el(), legend: el(),
  roundTitle: el(), roundLog: el(), autoButton: el(), panelTabs: el(),
});
console.log("api:", Object.keys(view).join(", "));

function step(seconds, label) {
  const frames = Math.round(seconds * 30);
  for (let i = 0; i < frames; i += 1) {
    clock += 1000 / 30;
    if (rafCb) { const cb = rafCb; rafCb = null; cb(clock); }
  }
  for (const node of data.nodes) {
    if (!Number.isFinite(node.x) || !Number.isFinite(node.y)) {
      throw new Error(`${label}: node ${node.id} has bad coords x=${node.x} y=${node.y}`);
    }
  }
  console.log(`ok: ${label}`);
}

view.load(data);
step(1, "chain idle");
view.nextRound();
step(12, "chain round playback (all beats)");
// click-select a company node mid-state
const company = data.nodes.find((node) => node.type === "company");
listeners.canvas.mousedown({clientX: 10, clientY: 10});
listeners.window.mouseup({});
listeners.canvas.click({clientX: company.x, clientY: company.y}); // may miss due to camera; fine
step(1, "after click");
console.log("mode ->", view.cycleViewMode());
step(3, "map mode");
view.nextRound();
step(12, "map round playback");
console.log("mode ->", view.cycleViewMode());
step(4, "globe idle (auto-spin)");
// drag-rotate the globe
listeners.canvas.mousedown({clientX: 600, clientY: 300});
for (let x = 600; x <= 760; x += 20) listeners.window.mousemove({clientX: x, clientY: 300});
listeners.window.mouseup({});
step(4, "globe after drag (spin pause + resume)");
view.nextRound();
step(12, "globe round playback");
console.log("mode ->", view.cycleViewMode());
step(2, "back to chain");
view.nextRound();
step(12, "chain second playback");
view.resetPlayback();
step(1, "after reset");
console.log(`\nALL PASSED — ${ctxCalls.count} ctx calls, no exceptions, no NaN coordinates`);
