"""Export the latest run's Value Chain view (graph + rounds + verdict + scenarios)
as a single self-contained HTML file viewable offline.

Usage:  python export_value_chain.py  [output_path]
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


def newest_payload(folder: str, offset: int = 0) -> dict | None:
    directory = CACHE / folder
    files = sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime) if directory.exists() else []
    if not files or offset >= len(files):
        return None
    data = json.loads(files[-1 - offset].read_text(encoding="utf-8"))
    return data.get("payload", data)


def extract_style(index_html: str) -> str:
    match = re.search(r"<style>(.*?)</style>", index_html, re.S)
    return match.group(1) if match else ""


def render_html(result: dict) -> str:
    round_simulation = result.get("round_simulation") or {}
    interaction_graph = result.get("interaction_graph") or {}
    index_html = (WEB / "index.html").read_text(encoding="utf-8")
    style = extract_style(index_html)
    adapter_js = (WEB / "value_chain_adapter.js").read_text(encoding="utf-8")
    canvas_js = (WEB / "value_chain_canvas.js").read_text(encoding="utf-8")

    event_summary = round_simulation.get("event_summary") or interaction_graph.get("event_summary", "")
    headline = round_simulation.get("headline", "")
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    # </script> inside the JSON would terminate the script block early.
    result_json = json.dumps(result, ensure_ascii=False).replace("</", "<\\/")

    html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Epersona Value Chain — {generated_at}</title>
<style>{style}
  body {{ padding: 12px; }}
  .export-header {{ margin: 0 0 10px 2px; }}
  .export-header h1 {{ font-size: 16px; margin: 0 0 4px; }}
  .export-header p {{ margin: 2px 0; font-size: 12.5px; opacity: 0.85; max-width: 1100px; }}
  .value-chain-output {{ display: block; }}
  .value-chain-shell {{ height: calc(100vh - 120px); min-height: 560px; }}
</style>
</head>
<body>
  <div class="export-header">
    <h1>Epersona Value Chain (offline export, {generated_at})</h1>
    <p>{event_summary}</p>
    {f'<p style="color:#facc15;font-weight:700">{headline}</p>' if headline else ''}
  </div>
  <div id="interactions" class="output value-chain-output active">
    <div class="value-chain-shell">
      <div class="value-chain-stage">
        <canvas id="valueChainCanvas"></canvas>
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
  if (data) {{
    view.load(data);
  }} else {{
    $("valueChainEmpty").textContent = "No interaction graph in the exported data.";
  }}
</script>
</body>
</html>
"""
    return html


def main() -> None:
    args = sys.argv[1:]
    graph_offset = 0
    if "--graph-offset" in args:
        index = args.index("--graph-offset")
        graph_offset = int(args[index + 1])
        del args[index : index + 2]
    graph_only = "--graph-only" in args
    if graph_only:
        args.remove("--graph-only")

    rebuild_source: Path | None = None
    if "--rebuild" in args:
        index = args.index("--rebuild")
        rebuild_source = Path(args[index + 1])
        del args[index : index + 2]

    json_source: Path | None = None
    if "--from-json" in args:
        index = args.index("--from-json")
        json_source = Path(args[index + 1])
        del args[index : index + 2]

    if json_source is not None:
        # Render a hand-authored scenario file (same shape as the RESULT payload).
        result = json.loads(json_source.read_text(encoding="utf-8"))
    elif rebuild_source is not None:
        # Re-render an existing export with the CURRENT JS/CSS, keeping its data.
        old_html = rebuild_source.read_text(encoding="utf-8")
        match = re.search(r"const RESULT = (\{.*?\});\n", old_html, re.S)
        if not match:
            raise SystemExit(f"Could not find RESULT data in {rebuild_source}")
        result = json.loads(match.group(1).replace("<\\/", "</"))
    else:
        round_simulation = None if graph_only else newest_payload("round_simulations")
        interaction_graph = newest_payload("interaction_graphs", graph_offset)
        scenario_branches = None if graph_only else newest_payload("scenario_branches")
        comparison = newest_payload("comparisons")
        if not interaction_graph:
            raise SystemExit("No interaction graph found in cache; run a multi-company simulation first.")
        result = {
            "interaction_graph": interaction_graph,
            "round_simulation": round_simulation,
            "scenario_branches": scenario_branches,
            "comparison": {"event_summary": (comparison or {}).get("event_summary", "")},
        }

    html = render_html(result)
    if args:
        target = Path(args[0])
    elif rebuild_source is not None:
        target = rebuild_source
    elif json_source is not None:
        OUTPUTS.mkdir(parents=True, exist_ok=True)
        target = OUTPUTS / f"{json_source.stem}.html"
    else:
        OUTPUTS.mkdir(parents=True, exist_ok=True)
        target = OUTPUTS / f"value_chain_{datetime.now().strftime('%Y%m%d_%H%M')}.html"
    target.write_text(html, encoding="utf-8")
    round_simulation = result.get("round_simulation") or {}
    interaction_graph = result.get("interaction_graph") or {}
    actors = [o.get("actor") for o in round_simulation.get("actor_outlooks", [])]
    print(f"exported: {target}")
    print(f"nodes={len(interaction_graph.get('nodes', []))} rounds={len(round_simulation.get('rounds', []))} outlooks={len(actors)}")
    if actors:
        print("actors:", ", ".join(str(a) for a in actors))


if __name__ == "__main__":
    main()
