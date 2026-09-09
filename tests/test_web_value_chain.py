import json
import shutil
import subprocess
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_value_chain_tab_exposes_canvas_controls() -> None:
    html = (PROJECT_ROOT / "app" / "web" / "index.html").read_text(encoding="utf-8")

    assert 'data-tab="interactions">가치사슬</button>' in html
    assert 'id="valueChainCanvas"' in html
    assert 'id="valueChainAutoBtn"' in html
    assert 'id="valueChainResetBtn"' not in html
    assert "valueChainView.showRoundComplete(index)" in html
    assert 'id="valueChainLegend"' in html
    assert 'id="valueChainPanelTabs"' in html
    assert 'data-panel="scenario"' in html
    assert 'id="valueChainScenarioDetail"' in html
    assert 'id="valueChainOverview"' in html


def test_mobile_value_chain_layout_prioritizes_the_stage() -> None:
    html = (PROJECT_ROOT / "app" / "web" / "index.html").read_text(encoding="utf-8")

    assert "min-height: clamp(480px, 68svh, 620px)" in html
    assert "flex-wrap: nowrap" in html
    assert "body.theater .value-chain-panel { display: none; }" in html
    assert "height: 100dvh" in html
    assert "valueChainView.pauseAutoPlay()" in html
    assert '<html lang="ko">' in html
    assert "viewport-fit=cover" in html
    assert "body.theater #askDrawer { display: none; }" in html


def test_fullscreen_only_goes_fullscreen() -> None:
    """전체화면 must not hijack the stage.

    It used to call startCinematic(), which forces the 3D globe and arms the
    autoplay chain — so the view flipped on entry and rounds advanced by
    themselves minutes later. Entering fullscreen may only resize/refit;
    playback stays behind the 라운드 재생 / 자동 재생 buttons.
    """
    html = (PROJECT_ROOT / "app" / "web" / "index.html").read_text(encoding="utf-8")

    body = html[html.index("function enterTheater()"): html.index("function exitTheater()")]
    for trigger in ("startCinematic", "enterTheaterPlayback", "playRound", "nextRound", "toggleAutoPlay"):
        assert trigger not in body, f"enterTheater() must not trigger playback ({trigger})"
    assert "valueChainView.fitView()" in body

    # The label set the expectation that it also plays; it doesn't.
    assert ">전체화면</button>" in html
    assert "전체화면 재생" not in html


def test_nothing_puts_the_stage_in_fullscreen_on_its_own() -> None:
    """Only the 전체화면 button may enter theater, and leaving the tab exits it.

    An intro-launched run used to add body.theater (plus globe + autoplay)
    while the app navigated straight to 종합, so the class stuck around: the
    page stayed scroll-locked and the next 가치사슬 click snapped into
    fullscreen unasked.
    """
    html = (PROJECT_ROOT / "app" / "web" / "index.html").read_text(encoding="utf-8")

    # enterTheater() is the only place that may turn theater on.
    assert html.count('classList.add("theater")') == 1
    enter_body = html[html.index("function enterTheater()"): html.index("function exitTheater()")]
    assert 'classList.add("theater")' in enter_body

    # Switching to any other tab drops it again.
    select_body = html[html.index("function selectTab(name)"): html.index("// Presets are the seven built-ins")]
    assert 'if (name !== "interactions") exitTheater();' in select_body

    # The intro's cinematic hand-off must not force the stage anywhere.
    # (The theater check above already covers it: the only add() lives in
    # enterTheater, so no other block can turn fullscreen on.)
    cinematic = html[html.index("if (window.__cinematic) {"):]
    cinematic = cinematic[: cinematic.index("} else {")]
    assert "startCinematic" not in cinematic
    assert 'selectTab("interactions")' not in cinematic


def test_intro_run_errors_are_safe_and_retryable() -> None:
    html = (PROJECT_ROOT / "app" / "web" / "index.html").read_text(encoding="utf-8")

    assert "function userFacingRunError(value)" in html
    assert "function showRunFailure(message)" in html
    assert 'overlay.classList.add("intro-error")' in html
    assert "Failed to start run: ${await res.text()}" not in html


def test_value_chain_adapter_accepts_schema_variants() -> None:
    if not shutil.which("node"):
        pytest.skip("Node.js is required for frontend adapter smoke test.")

    script = r"""
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync('app/web/value_chain_adapter.js', 'utf8');
const context = { window: {} };
vm.createContext(context);
vm.runInContext(code, context);
const result = {
  interaction_graph: {
    event_summary: 'HBM shortage reshapes AI accelerator value chain.',
    confidence: 0.82,
    nodes: [
      { id: 'nvidia', name: 'NVIDIA', type: 'company', value_chain_stage: 'core', importance: 'high', summary: 'GPU platform leader.' },
      { id: 'skh', name: 'SK hynix', type: 'company', value_chain_stage: 'upstream', importance: 'high', summary: 'HBM supplier.' },
      { id: 'tsmc', name: 'TSMC', type: 'supplier', value_chain_stage: 'upstream', importance: 'medium', summary: 'Advanced foundry.' },
      { id: 'cloud', name: 'Cloud Buyers', type: 'customer', value_chain_stage: 'downstream', importance: 'medium', summary: 'Hyperscaler demand.' }
    ],
    edges: [
      { from: 'nvidia', to: 'skh', relationship: 'depends_on', strength: 'high', value_flow: 'capacity', label: 'HBM access' },
      { from: 'tsmc', to: 'nvidia', relationship: 'supplies_to', strength: 'medium', value_flow: 'materials', label: 'CoWoS supply' },
      { from: 'cloud', to: 'nvidia', relationship: 'pressures', strength: 'high', value_flow: 'demand', label: 'delivery pressure' }
    ],
    bottleneck_nodes: ['skh']
  },
  round_simulation: {
    rounds: [{
      round_number: 1,
      title: 'Allocation',
      actions: [{
        actor: 'Market shock',
        action: 'forces customers to pressure accelerator supply',
        targets: ['Cloud Buyers'],
        rationale: 'demand remains stronger than supply'
      }]
    }]
  },
  scenario_branches: {
    scenarios: [{
      name: 'Tight supply persists',
      probability: 'medium',
      core_assumption: 'HBM remains scarce',
      trigger_conditions: ['yield issue'],
      market_implications: ['premium pricing'],
      early_indicators: ['lead times']
    }]
  }
};
const viz = context.window.EpersonaValueChainAdapter.build(result);
console.log(JSON.stringify({
  nodes: viz.nodes.length,
  edges: viz.edges.length,
  roundTargets: viz.rounds[0].actions[0].targets.length,
  fallbackActorId: viz.rounds[0].actions[0].actorId,
  scenarios: viz.scenarios.length,
  legendNodeTypes: viz.legend.nodeTypes.length,
  firstStage: viz.nodes[0].stage,
  firstFlow: viz.edges[0].valueFlow
}));
"""
    completed = subprocess.run(
        ["node", "-e", script],
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )

    smoke = json.loads(completed.stdout)

    assert smoke == {
        "nodes": 4,
        "edges": 3,
        "roundTargets": 1,
        "fallbackActorId": "cloud",
        "scenarios": 1,
        "legendNodeTypes": 7,
        "firstStage": "core",
        "firstFlow": "capacity",
    }


def test_mobile_canvas_focus_zoom_and_skip_behavior() -> None:
    if not shutil.which("node"):
        pytest.skip("Node.js is required for frontend canvas smoke test.")

    completed = subprocess.run(
        [
            "node",
            "tools/canvas_smoke.js",
            "demo_scenarios/power_crunch.json",
            "--mobile",
        ],
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    assert "ok: mobile safe focus" in completed.stdout
    assert "page stayed put" in completed.stdout
    assert "mobile default graph opens at" in completed.stdout
    assert "mobile pinch zoom reaches 6.00x" in completed.stdout
    assert "mobile pinch zoom-out reaches 0.25x" in completed.stdout
    assert "mobile pinch stays anchored under the fingers" in completed.stdout
    assert "mobile direct tap selects" in completed.stdout
    assert "mobile touch cancellation resets gesture state" in completed.stdout
    assert "mobile one-finger pan moves without selecting" in completed.stdout
    assert "node keeps Round tab and scrolls to its actor card" in completed.stdout
    assert "node absent from round returns panel to top" in completed.stdout
    assert "round card focuses actor without changing panel tab" in completed.stdout
    assert "skip pauses autoplay and holds the current round" in completed.stdout
    assert "round chip opens completed state and holds it" in completed.stdout


def test_desktop_canvas_mouse_and_playback_behavior() -> None:
    if not shutil.which("node"):
        pytest.skip("Node.js is required for frontend canvas smoke test.")

    completed = subprocess.run(
        ["node", "tools/canvas_smoke.js", "demo_scenarios/power_crunch.json"],
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    assert "desktop wheel zoom keeps working" in completed.stdout
    assert "ALL PASSED" in completed.stdout
