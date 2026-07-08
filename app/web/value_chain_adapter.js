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

  const NODE_LABELS = {
    company: "Company",
    supplier: "Supplier",
    customer: "Customer",
    regulator: "Regulator",
    market_segment: "Market",
    resource: "Resource",
    other: "Other",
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

  const EDGE_LABELS = {
    depends_on: "Depends on",
    supplies_to: "Supplies",
    competes_with: "Competes",
    pressures: "Pressures",
    partners_with: "Partners",
    substitutes_for: "Substitutes",
    regulates: "Regulates",
    constrains: "Constrains",
    enables: "Enables",
    other: "Other",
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

  const STAGE_BUCKETS = {
    upstream: {x: -430, y: 25},
    resource: {x: -250, y: 225},
    core: {x: 0, y: 0},
    downstream: {x: 430, y: 25},
    market: {x: 270, y: 225},
    external: {x: 0, y: -255},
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

  function arrangeBucket(items, bucketName, stageName) {
    const bucket = STAGE_BUCKETS[stageName] || BUCKETS[bucketName] || BUCKETS.other;
    items.sort((a, b) => (b.degree || 0) - (a.degree || 0) || a.name.localeCompare(b.name));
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

  function stageForType(type) {
    if (type === "supplier") return "upstream";
    if (type === "resource") return "resource";
    if (type === "company") return "core";
    if (type === "customer") return "downstream";
    if (type === "market_segment") return "market";
    if (type === "regulator") return "external";
    return "other";
  }

  function computeDegree(nodes, graphEdges) {
    const degree = Object.fromEntries(nodes.map((node) => [node.id, 0]));
    for (const edge of graphEdges || []) {
      const source = edge.source || edge.from;
      const target = edge.target || edge.to;
      if (source in degree) degree[source] += edge.strength === "high" ? 2 : 1;
      if (target in degree) degree[target] += edge.strength === "high" ? 2 : 1;
    }
    for (const node of nodes) {
      node.degree = degree[node.id] || 0;
    }
  }

  function refineLayout(nodes, edges) {
    const companies = nodes.filter((node) => node.type === "company").sort((a, b) => b.degree - a.degree);
    if (companies.length === 1) {
      companies[0].x = 0;
      companies[0].y = 0;
    } else if (companies.length > 1) {
      const radius = Math.max(120, Math.min(230, 92 + companies.length * 24));
      companies.forEach((node, index) => {
        const angle = -Math.PI / 2 + (index / companies.length) * Math.PI * 2;
        node.x = Math.cos(angle) * radius * 0.82;
        node.y = Math.sin(angle) * radius * 0.62;
      });
    }

    const bottlenecks = nodes.filter((node) => node.isBottleneck);
    bottlenecks.forEach((node, index) => {
      node.x = -80 + index * 110;
      node.y = 245 + Math.sin(index) * 25;
    });

    const heavyNonCompanies = nodes
      .filter((node) => node.type !== "company" && !node.isBottleneck && node.degree >= 3)
      .sort((a, b) => b.degree - a.degree);
    heavyNonCompanies.slice(0, 4).forEach((node, index) => {
      const angle = Math.PI / 4 + index * (Math.PI / 2.7);
      node.x = Math.cos(angle) * 310;
      node.y = Math.sin(angle) * 210;
    });

    // Small deterministic separation pass to reduce overlapping labels without
    // making the layout non-reproducible.
    for (let pass = 0; pass < 12; pass += 1) {
      for (let i = 0; i < nodes.length; i += 1) {
        for (let j = i + 1; j < nodes.length; j += 1) {
          const a = nodes[i];
          const b = nodes[j];
          const dx = b.x - a.x;
          const dy = b.y - a.y;
          const distance = Math.max(1, Math.sqrt(dx * dx + dy * dy));
          const minimum = a.radius + b.radius + 28;
          if (distance >= minimum) continue;
          const push = (minimum - distance) / 2;
          const ux = dx / distance;
          const uy = dy / distance;
          a.x -= ux * push;
          a.y -= uy * push;
          b.x += ux * push;
          b.y += uy * push;
        }
      }
    }

    for (const edge of edges) {
      const source = nodes.find((node) => node.id === edge.from);
      const target = nodes.find((node) => node.id === edge.to);
      edge.sourceType = source ? source.type : "other";
      edge.targetType = target ? target.type : "other";
    }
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
      const type = node.node_type || node.type || "other";
      const stage = node.value_chain_stage || node.stage || stageForType(type);
      const isBottleneck = bottlenecks.has(normalize(node.id))
        || bottlenecks.has(normalize(node.label))
        || bottlenecks.has(normalize(node.name));
      return {
        id: String(node.id || `node_${index}`),
        name: String(node.label || node.name || node.id || `Node ${index + 1}`),
        role: titleCase(type),
        type,
        stage,
        importance: node.importance || "medium",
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
      const key = `${node.stage || "other"}:${node.type || "other"}`;
      byType[key] = byType[key] || [];
      byType[key].push(node);
    }
    Object.keys(byType).forEach((key) => {
      const [stage, type] = key.split(":");
      arrangeBucket(byType[key], type, stage);
    });
    return nodes;
  }

  function buildEdges(graph, nodes) {
    const ids = new Set(nodes.map((node) => node.id));
    return (graph.edges || [])
      .map((edge) => ({
        source: edge.source || edge.from,
        target: edge.target || edge.to,
        relationship: edge.relationship || "other",
        direction: edge.direction || "one_way",
        strength: edge.strength || "medium",
        value_flow: edge.value_flow || edge.valueFlow || "other",
        rationale: edge.rationale || "",
        label: edge.label || titleCase(edge.relationship || "other"),
      }))
      .filter((edge) => ids.has(edge.source) && ids.has(edge.target))
      .map((edge) => ({
        from: edge.source,
        to: edge.target,
        label: edge.label,
        relationship: edge.relationship,
        direction: edge.direction || "one_way",
        strength: edge.strength || "medium",
        valueFlow: edge.value_flow || edge.valueFlow || "other",
        color: EDGE_COLORS[edge.relationship] || EDGE_COLORS.other,
        width: strengthWidth(edge.strength),
        rationale: edge.rationale || "",
      }));
  }

  function buildRounds(roundSimulation, nodes) {
    return ((roundSimulation || {}).rounds || []).map((round, roundIndex) => {
      const actions = (round.actions || []).map((action) => {
        const targets = (action.affects || action.targets || [])
          .map((item) => findNodeId(nodes, item))
          .filter(Boolean);
        const actorId = findNodeId(nodes, action.actor) || targets[0] || "";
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
    if (Array.isArray(branches)) {
      return branches
        .map((branch, index) => branchToScenario(`scenario_${index + 1}`, branch.name || `Scenario ${index + 1}`, branch))
        .filter(Boolean);
    }
    if (branches && Array.isArray(branches.scenarios)) {
      return branches.scenarios
        .map((branch, index) => branchToScenario(`scenario_${index + 1}`, branch.name || `Scenario ${index + 1}`, branch))
        .filter(Boolean);
    }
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
    computeDegree(nodes, graph.edges || []);
    const edges = buildEdges(graph, nodes);
    refineLayout(nodes, edges);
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
      legend: {
        nodeTypes: Object.keys(NODE_LABELS).map((key) => ({
          key,
          label: NODE_LABELS[key],
          color: NODE_COLORS[key],
        })),
        relationships: Object.keys(EDGE_LABELS).map((key) => ({
          key,
          label: EDGE_LABELS[key],
          color: EDGE_COLORS[key],
        })),
      },
    };
  }

  window.EpersonaValueChainAdapter = {
    build,
    normalize,
  };
})();
