// Headless smoke test: drives the value-chain canvas through round playback,
// map/globe mode switches, and globe dragging using the real last-run payload.
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..");

// Usage: node tools/canvas_smoke.js [payload.json] [--mobile]
// Defaults to the newest world-session timestep under outputs/sessions/.
const mobileMode = process.argv.includes("--mobile");
function loadPayload() {
  const argPath = process.argv.slice(2).find((value) => !value.startsWith("--"));
  if (argPath) {
    const parsed = JSON.parse(fs.readFileSync(argPath, "utf8"));
    // /api/last-result backups wrap the simulation under payload.
    return parsed && parsed.payload ? parsed.payload : parsed;
  }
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
let frameTranslates = [];
let frameScales = [];
let lastCameraTranslate = null;
let lastCameraScale = null;
const ctx = new Proxy({}, {
  get(target, prop) {
    if (prop === "measureText") return () => ({width: 60});
    if (prop === "createRadialGradient" || prop === "createLinearGradient") {
      return () => ({addColorStop: () => {}});
    }
    if (typeof prop === "string") {
      return (...args) => {
        if (prop === "translate") frameTranslates.push(args);
        if (prop === "scale") frameScales.push(args);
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
const canvasWidth = mobileMode ? 390 : 1200;
const canvasHeight = mobileMode ? 520 : 620;
const canvasRect = () => ({
  left: 0, top: 0, right: canvasWidth, bottom: canvasHeight,
  width: canvasWidth, height: canvasHeight,
});
const roundJumper = {
  getBoundingClientRect: () => ({left: 12, right: 378, top: 52, bottom: 88, width: 366, height: 36}),
};
const mobileControls = {
  getBoundingClientRect: () => ({left: 8, right: 382, top: 472, bottom: 512, width: 374, height: 40}),
};
const canvas = {
  width: canvasWidth, height: canvasHeight,
  getContext: () => ctx,
  getBoundingClientRect: canvasRect,
  addEventListener: (name, fn) => { listeners.canvas[name] = fn; },
  parentElement: {
    querySelector: (selector) => {
      if (!mobileMode) return null;
      if (selector === ".round-jumper") return roundJumper;
      if (selector === ".value-chain-controls") return mobileControls;
      return null;
    },
  },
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
  innerWidth: mobileMode ? 390 : 1200,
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

let panelScrollCalls = 0;
let lastPanelScrollTop = null;
const firstPlayableRoundIndex = data.rounds.findIndex((round) =>
  round.actions.some((action) => action.actorId && data.nodes.some((node) => node.id === action.actorId)));
const firstPlayableAction = firstPlayableRoundIndex >= 0
  ? data.rounds[firstPlayableRoundIndex].actions.find((action) =>
    action.actorId && data.nodes.some((node) => node.id === action.actorId))
  : null;
const firstActorName = firstPlayableAction ? firstPlayableAction.actor : "";
const logScroller = {
  scrollTop: 0,
  getBoundingClientRect: () => ({left: 0, right: 390, top: 500, bottom: 700, width: 390, height: 200}),
  scrollTo: ({top}) => { logScroller.scrollTop = top; lastPanelScrollTop = top; panelScrollCalls += 1; },
};
const logRow = {
  dataset: {actor: firstActorName, node: firstPlayableAction ? firstPlayableAction.actorId : ""},
  classList: {add: () => {}, remove: () => {}},
  getBoundingClientRect: () => ({left: 0, right: 390, top: 760, bottom: 820, width: 390, height: 60}),
  scrollIntoView: () => { throw new Error("round playback attempted to scroll the page"); },
};
const roundLog = el();
roundLog.querySelectorAll = () => firstActorName ? [logRow] : [];
roundLog.closest = (selector) => selector === ".value-chain-panel-body" ? logScroller : null;
const autoButton = el();
function trackedClassList() {
  const values = new Set();
  return {
    add: (name) => values.add(name),
    remove: (name) => values.delete(name),
    toggle: (name, force) => force ? (values.add(name), true) : (values.delete(name), false),
    contains: (name) => values.has(name),
  };
}
const panelButtons = ["overview", "scenario", "round", "node"].map((name) => ({
  dataset: {panel: name}, classList: trackedClassList(), onclick: null,
}));
const panelSections = ["overview", "scenario", "round", "node"].map((name) => ({
  dataset: {panelSection: name}, classList: trackedClassList(),
}));
const panelRoot = {
  querySelectorAll: (selector) => selector === "[data-panel-section]" ? panelSections : [],
};
const panelTabs = el();
panelTabs.querySelectorAll = (selector) => selector === "[data-panel]" ? panelButtons : [];
panelTabs.closest = (selector) => selector === ".value-chain-panel" ? panelRoot : null;
const panelIsActive = (name) => panelButtons.find((button) => button.dataset.panel === name).classList.contains("active");

const view = window.EpersonaValueChainCanvas.create({
  canvas, empty: el(), detail: el(), overview: el(), scenarioDetail: el(),
  summary: el(), scenarioBar: el(), legend: el(),
  roundTitle: el(), roundLog, autoButton, panelTabs,
});
console.log("api:", Object.keys(view).join(", "));

function step(seconds, label) {
  const frames = Math.round(seconds * 30);
  for (let i = 0; i < frames; i += 1) {
    clock += 1000 / 30;
    if (rafCb) {
      frameTranslates = [];
      frameScales = [];
      const cb = rafCb;
      rafCb = null;
      cb(clock);
      if (frameTranslates.length) lastCameraTranslate = frameTranslates[0];
      if (frameScales.length) lastCameraScale = frameScales[0];
    }
  }
  for (const node of data.nodes) {
    if (!Number.isFinite(node.x) || !Number.isFinite(node.y)) {
      throw new Error(`${label}: node ${node.id} has bad coords x=${node.x} y=${node.y}`);
    }
  }
  console.log(`ok: ${label}`);
}

function selectCanvasNode(node) {
  const point = {
    clientX: lastCameraTranslate[0] + node.x * lastCameraScale[0],
    clientY: lastCameraTranslate[1] + node.y * lastCameraScale[1],
  };
  if (mobileMode) {
    listeners.canvas.touchstart({touches: [point], preventDefault: () => {}});
    listeners.canvas.touchend({touches: [], changedTouches: [point]});
  } else {
    listeners.canvas.click(point);
  }
}

view.load(data);
step(1, "chain idle");
if (mobileMode) {
  if (!lastCameraScale || lastCameraScale[0] < 0.49) {
    throw new Error(`mobile default fit is too small: ${lastCameraScale ? lastCameraScale[0] : "unknown"}`);
  }
  console.log(`ok: mobile default graph opens at ${lastCameraScale[0].toFixed(2)}x`);
  const noDefault = () => {};
  const pinchMidpoint = {x: 195, y: 260};
  const anchoredWorld = {
    x: (pinchMidpoint.x - lastCameraTranslate[0]) / lastCameraScale[0],
    y: (pinchMidpoint.y - lastCameraTranslate[1]) / lastCameraScale[1],
  };
  listeners.canvas.touchstart({
    touches: [{clientX: 185, clientY: 260}, {clientX: 205, clientY: 260}],
    preventDefault: noDefault,
  });
  listeners.canvas.touchmove({
    touches: [{clientX: 10, clientY: 260}, {clientX: 380, clientY: 260}],
    preventDefault: noDefault,
  });
  listeners.canvas.touchend({touches: []});
  step(2, "mobile extended pinch zoom");
  if (!lastCameraScale || lastCameraScale[0] < 5.8) {
    throw new Error(`mobile pinch zoom stopped at ${lastCameraScale ? lastCameraScale[0] : "unknown"}`);
  }
  console.log(`ok: mobile pinch zoom reaches ${lastCameraScale[0].toFixed(2)}x`);
  const anchoredScreen = {
    x: lastCameraTranslate[0] + anchoredWorld.x * lastCameraScale[0],
    y: lastCameraTranslate[1] + anchoredWorld.y * lastCameraScale[1],
  };
  if (Math.abs(anchoredScreen.x - pinchMidpoint.x) > 2 || Math.abs(anchoredScreen.y - pinchMidpoint.y) > 2) {
    throw new Error(`pinch anchor drifted to ${anchoredScreen.x.toFixed(1)},${anchoredScreen.y.toFixed(1)}`);
  }
  console.log("ok: mobile pinch stays anchored under the fingers");
  listeners.canvas.touchstart({
    touches: [{clientX: 10, clientY: 260}, {clientX: 380, clientY: 260}],
    preventDefault: noDefault,
  });
  listeners.canvas.touchmove({
    touches: [{clientX: 190, clientY: 260}, {clientX: 200, clientY: 260}],
    preventDefault: noDefault,
  });
  listeners.canvas.touchend({touches: []});
  step(2, "mobile extended pinch zoom out");
  if (!lastCameraScale || Math.abs(lastCameraScale[0] - 0.25) > 0.02) {
    throw new Error(`mobile pinch zoom-out stopped at ${lastCameraScale ? lastCameraScale[0] : "unknown"}`);
  }
  console.log(`ok: mobile pinch zoom-out reaches ${lastCameraScale[0].toFixed(2)}x`);
  view.fitView();
  step(2, "mobile fit after pinch");
  const tappableCompany = data.nodes.find((node) => {
    if (node.type !== "company") return false;
    const x = lastCameraTranslate[0] + node.x * lastCameraScale[0];
    const y = lastCameraTranslate[1] + node.y * lastCameraScale[1];
    return x > 20 && x < canvasWidth - 20 && y > 100 && y < 450;
  });
  if (!tappableCompany) throw new Error("mobile fit left no company in the tappable stage area");
  const tapPoint = {
    clientX: lastCameraTranslate[0] + tappableCompany.x * lastCameraScale[0],
    clientY: lastCameraTranslate[1] + tappableCompany.y * lastCameraScale[1],
  };
  listeners.canvas.touchstart({touches: [tapPoint], preventDefault: noDefault});
  listeners.canvas.touchend({touches: [], changedTouches: [tapPoint]});
  if (view.selectedNodeName() !== tappableCompany.name) {
    throw new Error(`mobile tap did not select ${tappableCompany.name}`);
  }
  console.log(`ok: mobile direct tap selects ${tappableCompany.name}`);
  listeners.canvas.touchstart({touches: [tapPoint], preventDefault: noDefault});
  listeners.canvas.touchcancel({});
  listeners.canvas.click(tapPoint);
  if (view.selectedNodeName() !== tappableCompany.name) throw new Error("touch cancellation left canvas stuck dragging");
  console.log("ok: mobile touch cancellation resets gesture state");
  const panStartTranslate = [...lastCameraTranslate];
  const panEnd = {clientX: tapPoint.clientX + 36, clientY: tapPoint.clientY + 24};
  listeners.canvas.touchstart({touches: [tapPoint], preventDefault: noDefault});
  listeners.canvas.touchmove({touches: [panEnd], preventDefault: noDefault});
  listeners.canvas.touchend({touches: [], changedTouches: [panEnd]});
  step(1, "mobile one-finger pan");
  if (lastCameraTranslate[0] - panStartTranslate[0] < 30 || lastCameraTranslate[1] - panStartTranslate[1] < 18) {
    throw new Error("mobile one-finger pan did not move the camera");
  }
  if (view.selectedNodeName() !== tappableCompany.name) throw new Error("mobile pan was mistaken for a tap");
  console.log("ok: mobile one-finger pan moves without selecting");
  view.fitView();
  step(2, "mobile fit after pan");
  if (firstPlayableRoundIndex < 0) throw new Error("payload has no playable actor round");
  view.playRound(firstPlayableRoundIndex);
  step(2, "mobile first-beat focus");
  const actor = data.nodes.find((node) => node.id === firstPlayableAction.actorId);
  if (!actor || !lastCameraTranslate || !lastCameraScale) {
    throw new Error("mobile focus probe could not observe the first actor camera transform");
  }
  const actorScreenY = lastCameraTranslate[1] + actor.y * lastCameraScale[1];
  const jumperBox = roundJumper.getBoundingClientRect();
  const controlsBox = mobileControls.getBoundingClientRect();
  const expectedSafeY = ((jumperBox.bottom + 12) + (controlsBox.top - 12)) / 2;
  if (Math.abs(actorScreenY - expectedSafeY) > 3) {
    throw new Error(`mobile actor focus y=${actorScreenY.toFixed(1)}, expected safe y=${expectedSafeY}`);
  }
  if (panelScrollCalls < 1) throw new Error("round log did not scroll its own panel");
  console.log(`ok: mobile safe focus y=${actorScreenY.toFixed(1)}; page stayed put`);
  step(10, "chain round playback (all beats)");

  // A canvas node keeps the explicitly selected panel and navigates that
  // panel to the matching actor row. A node absent from the round goes top.
  view.showRoundComplete(firstPlayableRoundIndex);
  step(2, "round panel navigation setup");
  panelButtons.find((button) => button.dataset.panel === "round").onclick();
  panelScrollCalls = 0;
  lastPanelScrollTop = null;
  logScroller.scrollTop = 0;
  const actorNode = data.nodes.find((node) => node.id === firstPlayableAction.actorId);
  selectCanvasNode(actorNode);
  if (!panelIsActive("round") || panelIsActive("node")) throw new Error("canvas node forced the inspector to Node");
  if (panelScrollCalls !== 1 || !(lastPanelScrollTop > 0)) throw new Error("round panel did not move to selected actor");
  console.log("ok: node keeps Round tab and scrolls to its actor card");

  const absentNode = data.nodes.find((node) =>
    node.id !== actorNode.id && !data.rounds[firstPlayableRoundIndex].actions.some((action) => action.actorId === node.id));
  if (!absentNode) throw new Error("payload needs a node absent from the tested round");
  logScroller.scrollTop = 91;
  lastPanelScrollTop = null;
  selectCanvasNode(absentNode);
  if (lastPanelScrollTop !== 0) throw new Error("missing round actor did not return panel to top");
  console.log("ok: node absent from round returns panel to top");

  // Clicking a round card selects/focuses its canvas actor but keeps Round.
  if (typeof logRow.onclick !== "function") throw new Error("round actor card is not clickable");
  logRow.onclick();
  step(2, "round card actor focus");
  if (view.selectedNodeName() !== actorNode.name || !panelIsActive("round")) {
    throw new Error("round card did not select its actor without leaving Round");
  }
  const cardActorX = lastCameraTranslate[0] + actorNode.x * lastCameraScale[0];
  const cardActorY = lastCameraTranslate[1] + actorNode.y * lastCameraScale[1];
  if (Math.abs(cardActorX - canvasWidth / 2) > 3 || Math.abs(cardActorY - expectedSafeY) > 3) {
    throw new Error(`round card did not focus its actor on the canvas: x=${cardActorX.toFixed(1)}, y=${cardActorY.toFixed(1)}, expected=${(canvasWidth / 2).toFixed(1)},${expectedSafeY.toFixed(1)}`);
  }
  console.log("ok: round card focuses actor without changing panel tab");
} else {
  const wheelStartZoom = lastCameraScale[0];
  listeners.canvas.wheel({clientX: 600, clientY: 310, deltaY: -100, preventDefault: () => {}});
  step(1, "desktop wheel zoom");
  if (lastCameraScale[0] <= wheelStartZoom) throw new Error("desktop wheel did not zoom in");
  console.log("ok: desktop wheel zoom keeps working");
  view.fitView();
  step(2, "desktop fit after wheel");
  view.nextRound();
  step(12, "chain round playback (all beats)");
}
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
if (mobileMode) {
  view.playRound(firstPlayableRoundIndex);
  view.toggleAutoPlay();
  step(1, "mobile theater-style autoplay");
  const roundBeforeSkip = view.currentRoundNumber();
  view.skipBeats();
  if (autoButton.textContent !== "자동 재생") {
    throw new Error("skip did not pause autoplay");
  }
  step(3, "mobile skipped round hold");
  if (view.currentRoundNumber() !== roundBeforeSkip) {
    throw new Error("skip advanced to the next round");
  }
  console.log("ok: skip pauses autoplay and holds the current round");
  if (!view.showRoundComplete(firstPlayableRoundIndex)) {
    throw new Error("round chip API left the selected round playing");
  }
  const completedRound = view.currentRoundNumber();
  step(3, "mobile round-chip completed state");
  if (view.currentRoundNumber() !== completedRound || autoButton.textContent !== "자동 재생") {
    throw new Error("completed round chip state did not remain static");
  }
  console.log("ok: round chip opens completed state and holds it");
}
view.resetPlayback();
step(1, "after reset");
console.log(`\nALL PASSED — ${ctxCalls.count} ctx calls, no exceptions, no NaN coordinates`);
