(function () {
  "use strict";

  const NODE_COLORS = {
    company: "#22c55e",
    supplier: "#f97316",
    customer: "#0ea5e9",
    regulator: "#a855f7",
    market_segment: "#ef4444",
    resource: "#ec4899",
    other: "#94a3b8",
  };

  const EDGE_COLORS = {
    depends_on: "#facc15",
    supplies_to: "#22c55e",
    competes_with: "#ef4444",
    pressures: "#fb7185",
    partners_with: "#38bdf8",
    substitutes_for: "#a78bfa",
    regulates: "#c084fc",
    constrains: "#f97316",
    enables: "#2dd4bf",
    other: "#64748b",
  };

  const BUCKETS = {
    supplier: {x: -430, y: 40},
    resource: {x: -230, y: 230},
    company: {x: 20, y: 0},
    customer: {x: 420, y: -80},
    market_segment: {x: 430, y: 170},
    regulator: {x: -60, y: -250},
    other: {x: 40, y: 280},
  };

  function normalize(value) {
    return String(value || "")
      .toLowerCase()
      .replace(/[^a-z0-9가-힣]+/g, "");
  }

  function titleCase(value) {
    return String(value || "other")
      .replaceAll("_", " ")
      .replace(/\b\w/g, (char) => char.toUpperCase());
  }

  function strengthWidth(value) {
    if (value === "high") return 3.4;
    if (value === "medium") return 2.3;
    return 1.4;
  }

  function radiusFor(nodeType, isBottleneck) {
    if (isBottleneck) return 72;
    if (nodeType === "company") return 66;
    if (nodeType === "resource") return 60;
    return 54;
  }

  function arrangeBucket(items, bucketName) {
    const bucket = BUCKETS[bucketName] || BUCKETS.other;
    if (items.length === 1) {
      items[0].x = bucket.x;
      items[0].y = bucket.y;
      return;
    }
    const spread = bucketName === "company" ? 150 : 118;
    const vertical = bucketName === "company" ? 88 : 96;
    const start = -(items.length - 1) / 2;
    items.forEach((item, index) => {
      const offset = start + index;
      item.x = bucket.x + Math.sin(index * 1.7) * spread;
      item.y = bucket.y + offset * vertical;
    });
  }

  function findNodeId(nodes, text) {
    const needle = normalize(text);
    if (!needle) return "";
    const exact = nodes.find((node) => normalize(node.id) === needle || normalize(node.name) === needle);
    if (exact) return exact.id;
    const fuzzy = nodes.find((node) => {
      const id = normalize(node.id);
      const name = normalize(node.name);
      return id.includes(needle) || needle.includes(id) || name.includes(needle) || needle.includes(name);
    });
    return fuzzy ? fuzzy.id : "";
  }

  function buildNodes(graph) {
    const bottlenecks = new Set((graph.bottleneck_nodes || []).map(normalize));
    const nodes = (graph.nodes || []).map((node, index) => {
      const type = node.node_type || "other";
      const isBottleneck = bottlenecks.has(normalize(node.id)) || bottlenecks.has(normalize(node.label));
      return {
        id: String(node.id || `node_${index}`),
        name: String(node.label || node.id || `Node ${index + 1}`),
        role: titleCase(type),
        type,
        color: NODE_COLORS[type] || NODE_COLORS.other,
        radius: radiusFor(type, isBottleneck),
        summary: String(node.summary || ""),
        isBottleneck,
        x: 0,
        y: 0,
      };
    });

    const byType = {};
    for (const node of nodes) {
      const key = node.type || "other";
      byType[key] = byType[key] || [];
      byType[key].push(node);
    }
    Object.keys(byType).forEach((type) => arrangeBucket(byType[type], type));
    return nodes;
  }

  function buildEdges(graph, nodes) {
    const ids = new Set(nodes.map((node) => node.id));
    return (graph.edges || [])
      .filter((edge) => ids.has(edge.source) && ids.has(edge.target))
      .map((edge) => ({
        from: edge.source,
        to: edge.target,
        label: titleCase(edge.relationship),
        relationship: edge.relationship || "other",
        direction: edge.direction || "one_way",
        strength: edge.strength || "medium",
        color: EDGE_COLORS[edge.relationship] || EDGE_COLORS.other,
        width: strengthWidth(edge.strength),
        rationale: edge.rationale || "",
      }));
  }

  function buildRounds(roundSimulation, nodes) {
    return ((roundSimulation || {}).rounds || []).map((round, roundIndex) => {
      const actions = (round.actions || []).map((action) => {
        const actorId = findNodeId(nodes, action.actor);
        const targets = (action.affects || [])
          .map((item) => findNodeId(nodes, item))
          .filter(Boolean);
        return {
          actor: action.actor || "Unknown",
          actorId,
          text: action.action || "",
          rationale: action.rationale || "",
          targets,
        };
      });
      return {
        number: round.round_number || roundIndex + 1,
        title: round.title || `Round ${roundIndex + 1}`,
        actions,
        marketEffects: round.market_effects || [],
        updatedBottlenecks: round.updated_bottlenecks || [],
      };
    });
  }

  function branchToScenario(key, label, branch) {
    if (!branch) return null;
    return {
      key,
      label,
      name: branch.name || label,
      probability: branch.probability || "",
      coreAssumption: branch.core_assumption || "",
      triggerConditions: branch.trigger_conditions || [],
      companyImpacts: branch.company_impacts || [],
      marketImplications: branch.market_implications || [],
      earlyIndicators: branch.early_indicators || [],
    };
  }

  function buildScenarios(branches) {
    return [
      branchToScenario("base", "Base", branches && branches.base_case),
      branchToScenario("upside", "Upside", branches && branches.upside_case),
      branchToScenario("downside", "Downside", branches && branches.downside_case),
      branchToScenario("shock", "Shock", branches && branches.policy_or_supply_shock_case),
    ].filter(Boolean);
  }

  function build(result) {
    const graph = result && result.interaction_graph;
    if (!graph || !Array.isArray(graph.nodes) || !graph.nodes.length) {
      return null;
    }
    const nodes = buildNodes(graph);
    const edges = buildEdges(graph, nodes);
    return {
      eventSummary: graph.event_summary || (result.comparison || {}).event_summary || "",
      confidence: graph.confidence || 0,
      nodes,
      edges,
      bottlenecks: graph.bottleneck_nodes || [],
      leverageShifts: graph.leverage_shifts || [],
      unknowns: graph.unknowns || [],
      rounds: buildRounds(result.round_simulation, nodes),
      scenarios: buildScenarios(result.scenario_branches),
    };
  }

  window.EpersonaValueChainAdapter = {
    build,
    normalize,
  };
})();
