"""Export a single-button offline showcase: intro globe -> click the chip ->
fullscreen playback of the cached simulation with manual view switching
(Value Chain / World Map / 3D Globe).

Usage:  python export_showcase.py  [output_path]
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "app" / "web"
CACHE = ROOT / "cache"
OUTPUTS = ROOT / "outputs"

CHIP_LABEL = "AI 데이터센터 전력 부족"


def newest_payload(folder: str) -> dict | None:
    directory = CACHE / folder
    files = sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime) if directory.exists() else []
    if not files:
        return None
    data = json.loads(files[-1].read_text(encoding="utf-8"))
    return data.get("payload", data)


def main() -> None:
    round_simulation = newest_payload("round_simulations")
    interaction_graph = newest_payload("interaction_graphs")
    scenario_branches = newest_payload("scenario_branches")
    comparison = newest_payload("comparisons")
    if not interaction_graph:
        raise SystemExit("No interaction graph in cache; run a simulation first.")

    result = {
        "interaction_graph": interaction_graph,
        "round_simulation": round_simulation,
        "scenario_branches": scenario_branches,
        "comparison": {"event_summary": (comparison or {}).get("event_summary", "")},
    }

    index_html = (WEB / "index.html").read_text(encoding="utf-8")
    style_match = re.search(r"<style>(.*?)</style>", index_html, re.S)
    style = style_match.group(1) if style_match else ""
    adapter_js = (WEB / "value_chain_adapter.js").read_text(encoding="utf-8")
    canvas_js = (WEB / "value_chain_canvas.js").read_text(encoding="utf-8")

    headline = (round_simulation or {}).get("headline", "")
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    result_json = json.dumps(result, ensure_ascii=False).replace("</", "<\\/")

    html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Datacenter Power Crunch — Simulation</title>
<style>{style}
  body {{ margin: 0; overflow: hidden; background: #04060c; }}
  .value-chain-output {{ display: block; position: fixed; inset: 0; height: 100vh; margin: 0; border: 0; }}
  .value-chain-shell, .value-chain-stage, .value-chain-panel {{ height: 100vh; min-height: 100vh; }}
  #valueChainCanvas {{ height: 100vh; }}
  .showcase-badge {{
    position: absolute; top: 14px; left: 18px; z-index: 5; color: #93a4b8;
    font: 12px "Segoe UI", Arial, sans-serif; max-width: 46vw;
  }}
  .showcase-badge strong {{ color: #facc15; display: block; font-size: 13px; }}
</style>
</head>
<body>
  <div id="introOverlay">
    <canvas id="introGlobe"></canvas>
    <div class="intro-center">
      <h2>Corporate Persona Simulator</h2>
      <p class="intro-sub">시나리오를 선택하면 AI 기업 에이전트들의 라운드 시뮬레이션이 재생됩니다 (오프라인 결과)</p>
      <div class="intro-chips" style="margin-top:6px">
        <button class="intro-chip" id="playChip" style="font-size:15px;padding:13px 24px">⚡ {CHIP_LABEL}</button>
      </div>
    </div>
  </div>

  <div id="interactions" class="output value-chain-output active">
    <div class="value-chain-shell">
      <div class="value-chain-stage">
        <canvas id="valueChainCanvas"></canvas>
        <div class="showcase-badge"><strong>{headline}</strong>offline export · {generated_at}</div>
        <div id="valueChainEmpty" class="value-chain-empty">Loading...</div>
        <div class="value-chain-controls">
          <button id="valueChainFitBtn" type="button">Fit View</button>
          <button id="valueChainFilterBtn" type="button">Companies Only</button>
          <button id="valueChainWorldBtn" type="button">World Map</button>
          <button id="valueChainPlayBtn" type="button">Play Round</button>
          <button id="valueChainAutoBtn" type="button">Auto Play</button>
          <button id="valueChainResetBtn" type="button">Reset</button>
        </div>
      </div>
      <aside class="value-chain-panel">
        <div id="valueChainSummary">No value chain loaded.</div>
        <div id="valueChainPanelTabs" class="value-chain-panel-tabs">
          <button class="value-chain-panel-tab active" type="button" data-panel="overview">Overview</button>
          <button class="value-chain-panel-tab" type="button" data-panel="scenario">Scenario</button>
          <button class="value-chain-panel-tab" type="button" data-panel="round">Round</button>
          <button class="value-chain-panel-tab" type="button" data-panel="node">Node</button>
        </div>
        <div class="value-chain-panel-body">
          <section class="value-chain-panel-section active" data-panel-section="overview">
            <div id="valueChainOverview"></div>
            <div id="valueChainLegend"></div>
          </section>
          <section class="value-chain-panel-section" data-panel-section="scenario">
            <div id="valueChainScenarios" class="value-chain-scenarios"></div>
            <div id="valueChainScenarioDetail"></div>
          </section>
          <section class="value-chain-panel-section" data-panel-section="round">
            <div id="valueChainRoundTitle" class="value-chain-round-title">No round loaded.</div>
            <div id="valueChainRoundLog" class="value-chain-log"></div>
          </section>
          <section class="value-chain-panel-section" data-panel-section="node">
            <div id="valueChainDetail"></div>
          </section>
        </div>
      </aside>
    </div>
  </div>
<script>{adapter_js}</script>
<script>{canvas_js}</script>
<script>
  const RESULT = {result_json};
  const $ = (id) => document.getElementById(id);
  const view = window.EpersonaValueChainCanvas.create({{
    canvas: $("valueChainCanvas"),
    empty: $("valueChainEmpty"),
    detail: $("valueChainDetail"),
    overview: $("valueChainOverview"),
    scenarioDetail: $("valueChainScenarioDetail"),
    summary: $("valueChainSummary"),
    scenarioBar: $("valueChainScenarios"),
    legend: $("valueChainLegend"),
    roundTitle: $("valueChainRoundTitle"),
    roundLog: $("valueChainRoundLog"),
    autoButton: $("valueChainAutoBtn"),
    panelTabs: $("valueChainPanelTabs"),
  }});
  $("valueChainFitBtn").onclick = () => view.fitView();
  $("valueChainFilterBtn").onclick = () => {{
    const on = view.toggleCompaniesOnly();
    $("valueChainFilterBtn").textContent = on ? "Show All Nodes" : "Companies Only";
  }};
  $("valueChainWorldBtn").onclick = () => {{
    const mode = view.cycleViewMode();
    $("valueChainWorldBtn").textContent =
      mode === "chain" ? "World Map" : mode === "map" ? "3D Globe" : "Value Chain View";
  }};
  $("valueChainPlayBtn").onclick = () => view.nextRound();
  $("valueChainAutoBtn").onclick = () => view.toggleAutoPlay();
  $("valueChainResetBtn").onclick = () => view.resetPlayback();

  const data = window.EpersonaValueChainAdapter.build(RESULT);
  if (data) view.load(data);

  // ---- intro: rotating globe + single chip ----
  (function introInit() {{
    const overlay = $("introOverlay");
    const globeCanvas = $("introGlobe");
    const globeCtx = globeCanvas.getContext("2d");
    let introRunning = true;
    const startTime = performance.now();
    function drawIntroGlobe(now) {{
      if (!introRunning) return;
      const width = globeCanvas.width = globeCanvas.clientWidth * (window.devicePixelRatio || 1);
      const height = globeCanvas.height = globeCanvas.clientHeight * (window.devicePixelRatio || 1);
      globeCtx.setTransform(1, 0, 0, 1, 0, 0);
      globeCtx.clearRect(0, 0, width, height);
      const t = (now - startTime) / 1000;
      const ease = 1 - Math.pow(1 - Math.min(1, t / 2.8), 3);
      const radius = (Math.min(width, height) * (0.68 - 0.40 * ease)) / 2;
      const cx = width / 2;
      const cy = height / 2 - height * 0.10 * ease;
      const rot = t * 0.4;
      const glow = globeCtx.createRadialGradient(cx - radius * 0.35, cy - radius * 0.35, radius * 0.1, cx, cy, radius * 1.05);
      glow.addColorStop(0, "rgba(56,189,248,0.30)");
      glow.addColorStop(0.7, "rgba(30,58,138,0.35)");
      glow.addColorStop(1, "rgba(4,6,12,0.1)");
      globeCtx.fillStyle = glow;
      globeCtx.beginPath();
      globeCtx.arc(cx, cy, radius, 0, Math.PI * 2);
      globeCtx.fill();
      globeCtx.strokeStyle = "rgba(125,211,252,0.75)";
      globeCtx.lineWidth = 1.6;
      globeCtx.stroke();
      globeCtx.strokeStyle = "rgba(125,211,252,0.22)";
      globeCtx.lineWidth = 1;
      for (let i = 0; i < 9; i += 1) {{
        const lon = (i / 9) * Math.PI + rot;
        globeCtx.beginPath();
        globeCtx.ellipse(cx, cy, Math.max(0.6, radius * Math.abs(Math.cos(lon))), radius, 0, 0, Math.PI * 2);
        globeCtx.stroke();
      }}
      for (const lat of [-0.9, -0.55, -0.2, 0.2, 0.55, 0.9]) {{
        globeCtx.beginPath();
        globeCtx.ellipse(cx, cy + radius * lat * 0.85, radius * Math.cos(Math.asin(lat * 0.85)), radius * 0.10, 0, 0, Math.PI * 2);
        globeCtx.stroke();
      }}
      requestAnimationFrame(drawIntroGlobe);
    }}
    requestAnimationFrame(drawIntroGlobe);
    $("playChip").onclick = () => {{
      introRunning = false;
      overlay.classList.add("intro-hide");
      window.setTimeout(() => overlay.remove(), 750);
      window.setTimeout(() => {{
        view.fitView();
        view.startCinematic(); // rounds auto-play on the globe; views switch manually
      }}, 300);
    }};
  }})();
</script>
</body>
</html>
"""

    if len(sys.argv) > 1:
        target = Path(sys.argv[1])
    else:
        OUTPUTS.mkdir(parents=True, exist_ok=True)
        target = OUTPUTS / "ai_datacenter_showcase.html"
    target.write_text(html, encoding="utf-8")
    outlooks = (round_simulation or {}).get("actor_outlooks", [])
    print(f"exported: {target}")
    print(f"nodes={len(interaction_graph.get('nodes', []))} rounds={len((round_simulation or {}).get('rounds', []))} outlooks={len(outlooks)}")


if __name__ == "__main__":
    main()
