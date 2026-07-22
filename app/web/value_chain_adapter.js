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

  const OUTLOOK_META = {
    strong_up: {color: "#22ff88", arrow: "▲▲", label: "Strong Up"},
    up: {color: "#4ade80", arrow: "▲", label: "Up"},
    neutral: {color: "#94a3b8", arrow: "→", label: "Neutral"},
    down: {color: "#f87171", arrow: "▼", label: "Down"},
    strong_down: {color: "#ff3355", arrow: "▼▼", label: "Strong Down"},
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

  // Columns follow the value chain left-to-right: upstream -> core -> downstream -> market.
  // Resources sit below the flow they constrain; regulators/external actors sit above it.
  const STAGE_BUCKETS = {
    upstream: {x: -680, y: 0},
    resource: {x: -280, y: 300},
    core: {x: 0, y: 0},
    downstream: {x: 360, y: 20},
    market: {x: 700, y: 0},
    external: {x: 20, y: -320},
    other: {x: 120, y: 360},
  };

  // Rough HQ coordinates for the world-map mode.
  const COUNTRY_COORDS = {
    "united states": {lat: 39, lon: -98}, "usa": {lat: 39, lon: -98}, "us": {lat: 39, lon: -98},
    "south korea": {lat: 36.5, lon: 127.8}, "korea": {lat: 36.5, lon: 127.8},
    "taiwan": {lat: 23.8, lon: 121}, "japan": {lat: 36, lon: 138}, "china": {lat: 35, lon: 104},
    "netherlands": {lat: 52, lon: 5.3}, "germany": {lat: 51, lon: 10},
    "united kingdom": {lat: 54, lon: -2}, "uk": {lat: 54, lon: -2},
    "france": {lat: 46.5, lon: 2.5}, "india": {lat: 21, lon: 78}, "singapore": {lat: 1.4, lon: 103.8},
    "switzerland": {lat: 46.8, lon: 8.2}, "ireland": {lat: 53, lon: -8}, "sweden": {lat: 62, lon: 15},
    "canada": {lat: 56, lon: -106}, "australia": {lat: -25, lon: 134}, "saudi arabia": {lat: 24, lon: 45},
    "israel": {lat: 31, lon: 35}, "spain": {lat: 40, lon: -4}, "italy": {lat: 42.8, lon: 12.8},
    "denmark": {lat: 56, lon: 10}, "finland": {lat: 64, lon: 26}, "norway": {lat: 61, lon: 8},
    "brazil": {lat: -10, lon: -55}, "mexico": {lat: 23, lon: -102}, "hong kong": {lat: 22.3, lon: 114.2},
  };

  // Fallback HQ lookup for well-known companies when the model left hq_country empty.
  const COMPANY_COUNTRY = {
    nvidia: "united states", amd: "united states", advancedmicrodevices: "united states",
    intel: "united states", microsoft: "united states", alphabet: "united states",
    google: "united states", amazon: "united states", amazoncom: "united states",
    apple: "united states", meta: "united states", micron: "united states",
    microntechnology: "united states", qualcomm: "united states", broadcom: "united states",
    tesla: "united states", ibm: "united states", oracle: "united states",
    skhynix: "south korea", samsung: "south korea", samsungelectronics: "south korea",
    lgenergysolution: "south korea", hyundai: "south korea", hyundaimotor: "south korea",
    tsmc: "taiwan", taiwansemiconductor: "taiwan",
    taiwansemiconductormanufacturingcompany: "taiwan", mediatek: "taiwan",
    foxconn: "taiwan", honhai: "taiwan", ase: "taiwan",
    asml: "netherlands", nxp: "netherlands",
    tokyoelectron: "japan", sony: "japan", toyota: "japan", shinetsu: "japan",
    renesas: "japan", softbank: "japan",
    arm: "united kingdom", astrazeneca: "united kingdom", shell: "united kingdom",
    sap: "germany", siemens: "germany", infineon: "germany", basf: "germany",
    tencent: "china", alibaba: "china", byd: "china", smic: "china",
    nestle: "switzerland", roche: "switzerland", novartis: "switzerland",
    novonordisk: "denmark", ericsson: "sweden",
  };

  function geoPosition(country) {
    const meta = COUNTRY_COORDS[String(country || "").trim().toLowerCase()];
    if (!meta) return null;
    return {x: (meta.lon / 180) * 760, y: -(meta.lat / 90) * 350};
  }

  function assignGeoPositions(nodes) {
    const byCountry = new Map();
    nodes.forEach((node) => {
      node.geoX = null;
      node.geoY = null;
      if (!node.hqCountry || !geoPosition(node.hqCountry)) return;
      if (!byCountry.has(node.hqCountry)) byCountry.set(node.hqCountry, []);
      byCountry.get(node.hqCountry).push(node);
    });
    byCountry.forEach((group, country) => {
      const base = geoPosition(country);
      const meta = COUNTRY_COORDS[String(country || "").trim().toLowerCase()];
      group.forEach((node, index) => {
        const angle = (index / group.length) * Math.PI * 2 - Math.PI / 2;
        const radius = group.length > 1 ? 58 + 16 * (index % 2) : 0;
        node.geoX = base.x + Math.cos(angle) * radius;
        node.geoY = base.y + Math.sin(angle) * radius;
        // Spherical coordinates for the 3D globe mode (small per-node jitter).
        node.geoLat = meta.lat + (group.length > 1 ? Math.sin(angle) * 4 : 0);
        node.geoLon = meta.lon + (group.length > 1 ? Math.cos(angle) * 5 : 0);
      });
    });
    // Park nodes without a known HQ (clusters, markets, resources) along the bottom.
    const unknown = nodes.filter((node) => node.geoX === null);
    unknown.forEach((node, index) => {
      node.geoX = -420 + (index % 7) * 140;
      node.geoY = 440 + Math.floor(index / 7) * 110;
      node.geoLat = null;
      node.geoLon = null;
    });
  }

  // Known sector-specific stage labels in value-chain order. Nodes whose stage_detail
  // matches are sub-ordered along x inside their generic column, so e.g.
  // EDA -> Materials -> Equipment -> Fabless -> Foundry -> Memory -> OSAT read left-to-right.
  const STAGE_DETAIL_SEQUENCE = [
    // semiconductors
    "eda & ip", "materials & wafers", "semiconductor equipment", "fabless design",
    "foundry", "idm & memory", "osat, test & packaging", "distribution",
    // generic manufacturing / tech
    "components & semiconductors", "ems / odm assembly", "device oems",
    "platform & infrastructure software", "application & saas vendors", "it services & integrators",
    // energy / utilities / construction
    "exploration & production", "fuel & generation inputs", "power generation",
    "transmission & distribution", "construction & development", "engineering & construction",
    // demand side
    "cloud & compute infrastructure", "enterprise & consumer demand", "end demand",
  ];

  function stageDetailOrder(detail) {
    const token = String(detail || "").toLowerCase();
    if (!token) return -1;
    for (let i = 0; i < STAGE_DETAIL_SEQUENCE.length; i += 1) {
      const known = STAGE_DETAIL_SEQUENCE[i];
      if (token === known || token.includes(known) || known.includes(token)) return i;
    }
    return -1;
  }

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
    if (items.length === 1) {
      items[0].x = bucket.x;
      items[0].y = bucket.y;
      return;
    }

    // Sub-order the column by sector-specific stage sequence when stage_detail is known,
    // so nodes read along the value chain instead of landing at random offsets.
    const groups = new Map();
    items.forEach((item) => {
      const order = stageDetailOrder(item.stageDetail);
      const key = order >= 0 ? `o${String(order).padStart(3, "0")}` : `z${normalize(item.stageDetail) || "none"}`;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(item);
    });
    const orderedKeys = [...groups.keys()].sort();
    const columnSpread = orderedKeys.length > 1 ? 175 : 0;
    const startCol = -(orderedKeys.length - 1) / 2;
    orderedKeys.forEach((key, colIndex) => {
      const members = groups.get(key);
      members.sort((a, b) => (b.degree || 0) - (a.degree || 0) || a.name.localeCompare(b.name));
      const x = bucket.x + (startCol + colIndex) * columnSpread;
      const vertical = bucketName === "company" ? 96 : 104;
      const startRow = -(members.length - 1) / 2;
      members.forEach((item, rowIndex) => {
        item.x = x;
        item.y = bucket.y + (startRow + rowIndex) * vertical;
      });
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
    // Positions are assigned by value-chain stage in arrangeBucket; keep that
    // structure intact (no circular re-layout) and only resolve overlaps.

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
          // Separate mostly vertically so the value-chain column order stays readable.
          a.x -= ux * push * 0.35;
          a.y -= uy * push;
          b.x += ux * push * 0.35;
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
        stageDetail: String(node.stage_detail || ""),
        members: Array.isArray(node.members) ? node.members : [],
        hqCountry: String(node.hq_country || "") || (type === "company" ? COMPANY_COUNTRY[normalize(node.label || node.id)] || "" : ""),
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
        const publicMessages = (action.public_messages || []).map((message) => ({
          to: message.to || "",
          message: message.message || "",
          targetId: findNodeId(nodes, message.to),
        }));
        return {
          actor: action.actor || "Unknown",
          actorId,
          text: action.action || "",
          rationale: action.rationale || "",
          internalMoves: action.internal_moves || [],
          publicMessages,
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

  function buildVerdict(roundSimulation, nodes) {
    const sim = roundSimulation || {};
    const outlooks = (sim.actor_outlooks || []).map((item) => {
      const meta = OUTLOOK_META[item.direction] || OUTLOOK_META.neutral;
      const nodeId = findNodeId(nodes, item.actor);
      const outlook = {
        actor: item.actor || "",
        direction: item.direction || "neutral",
        conviction: item.conviction || "medium",
        horizon: item.horizon || "",
        rationale: item.rationale || "",
        isSelected: Boolean(item.is_selected_company),
        color: meta.color,
        arrow: meta.arrow,
        label: meta.label,
        nodeId,
      };
      if (nodeId) {
        const node = nodes.find((candidate) => candidate.id === nodeId);
        if (node && !node.outlook) node.outlook = outlook;
      }
      return outlook;
    });
    return {headline: sim.headline || "", outlooks};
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
    assignGeoPositions(nodes);
    nodes.forEach((node) => {
      node.chainX = node.x;
      node.chainY = node.y;
    });
    const verdict = buildVerdict(result.round_simulation, nodes);
    return {
      verdict,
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
