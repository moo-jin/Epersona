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
    company: "기업",
    supplier: "공급사",
    customer: "고객",
    regulator: "규제기관",
    market_segment: "수요 시장",
    resource: "핵심 자원·캐파(병목)",
    other: "기타",
  };

  // ONE palette for permanent edges AND the round flows riding them — a
  // colour must mean the same thing wherever it appears on the stage.
  // 빨강 압박·제약 / 주황 경쟁 / 초록 공급·협력·조력 / 노랑 규제 /
  // 파랑 의존 / 보라 대체 / 회색 기타. (공개 메시지 잔점은 #7dd3fc.)
  const EDGE_COLORS = {
    pressures: "#f87171",
    constrains: "#f87171",
    competes_with: "#fb923c",
    supplies_to: "#4ade80",
    enables: "#4ade80",
    partners_with: "#4ade80",
    regulates: "#facc15",
    depends_on: "#60a5fa",
    substitutes_for: "#a78bfa",
    other: "#64748b",
  };

  const EDGE_LABELS = {
    depends_on: "의존",
    supplies_to: "공급",
    competes_with: "경쟁",
    pressures: "압박",
    partners_with: "제휴",
    substitutes_for: "대체",
    regulates: "규제",
    constrains: "병목·제약",
    enables: "조력",
    other: "기타",
  };

  const OUTLOOK_META = {
    // Korean market convention: 상승 = red, 하락 = blue.
    strong_up: {color: "#ff4d6d", arrow: "▲▲", label: "Strong Up"},
    up: {color: "#f87171", arrow: "▲", label: "Up"},
    neutral: {color: "#94a3b8", arrow: "→", label: "Neutral"},
    down: {color: "#60a5fa", arrow: "▼", label: "Down"},
    strong_down: {color: "#3b82f6", arrow: "▼▼", label: "Strong Down"},
  };

  // Stage zones are packed from their measured extents (packStages) instead of
  // fixed anchors — fixed anchors let a crowded stage spill into its neighbours.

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

  // City-level HQ coordinates for well-known companies: nodes map to real HQ
  // locations instead of piling up on the country centroid.
  const COMPANY_HQ = {
    nvidia: {lat: 37.35, lon: -121.96}, advancedmicrodevices: {lat: 37.38, lon: -121.96},
    amd: {lat: 37.38, lon: -121.96}, intel: {lat: 37.39, lon: -121.96},
    apple: {lat: 37.33, lon: -122.03}, alphabet: {lat: 37.42, lon: -122.08},
    google: {lat: 37.42, lon: -122.08}, meta: {lat: 37.48, lon: -122.15},
    broadcom: {lat: 37.44, lon: -122.14}, openai: {lat: 37.77, lon: -122.42},
    microsoft: {lat: 47.64, lon: -122.13}, amazon: {lat: 47.62, lon: -122.34},
    amazoncom: {lat: 47.62, lon: -122.34}, aws: {lat: 47.62, lon: -122.34},
    micron: {lat: 43.61, lon: -116.2}, microntechnology: {lat: 43.61, lon: -116.2},
    qualcomm: {lat: 32.9, lon: -117.19}, tesla: {lat: 30.22, lon: -97.62},
    oracle: {lat: 30.27, lon: -97.74}, ibm: {lat: 41.11, lon: -73.72},
    skhynix: {lat: 37.28, lon: 127.44}, samsung: {lat: 37.26, lon: 127.03},
    samsungelectronics: {lat: 37.26, lon: 127.03}, lgenergysolution: {lat: 37.53, lon: 126.92},
    hyundai: {lat: 37.54, lon: 127.04},
    tsmc: {lat: 24.81, lon: 120.97}, taiwansemiconductor: {lat: 24.81, lon: 120.97},
    taiwansemiconductormanufacturing: {lat: 24.81, lon: 120.97},
    mediatek: {lat: 24.78, lon: 121.0}, foxconn: {lat: 25.07, lon: 121.52}, honhai: {lat: 25.07, lon: 121.52},
    tokyoelectron: {lat: 35.68, lon: 139.76}, sony: {lat: 35.63, lon: 139.74},
    toyota: {lat: 35.08, lon: 137.15}, shinetsu: {lat: 35.68, lon: 139.76}, softbank: {lat: 35.66, lon: 139.75},
    asml: {lat: 51.42, lon: 5.4}, nxp: {lat: 51.44, lon: 5.47},
    arm: {lat: 52.2, lon: 0.12}, astrazeneca: {lat: 52.2, lon: 0.13}, shell: {lat: 51.51, lon: -0.13},
    sap: {lat: 49.29, lon: 8.64}, siemens: {lat: 48.14, lon: 11.58}, infineon: {lat: 48.26, lon: 11.66},
    tencent: {lat: 22.54, lon: 114.06}, alibaba: {lat: 30.19, lon: 120.19},
    byd: {lat: 22.56, lon: 114.06}, smic: {lat: 31.18, lon: 121.6},
    nestle: {lat: 46.46, lon: 6.84}, roche: {lat: 47.56, lon: 7.61}, novartis: {lat: 47.56, lon: 7.59},
    novonordisk: {lat: 55.73, lon: 12.4}, ericsson: {lat: 59.4, lon: 17.95},
    nextera: {lat: 26.71, lon: -80.05}, nexteraenergy: {lat: 26.71, lon: -80.05},
    dukeenergy: {lat: 35.23, lon: -80.84},
  };

  function lookupCompanyCountry(label) {
    const token = normalize(label);
    if (!token) return "";
    if (COMPANY_COUNTRY[token]) return COMPANY_COUNTRY[token];
    const keys = Object.keys(COMPANY_COUNTRY).sort((a, b) => b.length - a.length);
    for (const key of keys) {
      if (key.length >= 5 && token.includes(key)) return COMPANY_COUNTRY[key];
    }
    return "";
  }

  function lookupCompanyGeo(label) {
    const token = normalize(label);
    if (!token) return null;
    if (COMPANY_HQ[token]) return COMPANY_HQ[token];
    // Substring match handles labels like "SK hynix / HBM & Memory".
    // Longest keys first; short keys (< 5 chars) require exact match to avoid
    // false hits like "arm" inside "pharma".
    const keys = Object.keys(COMPANY_HQ).sort((a, b) => b.length - a.length);
    for (const key of keys) {
      if (key.length >= 5 && token.includes(key)) return COMPANY_HQ[key];
    }
    return null;
  }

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
    const placed = [];
    nodes.forEach((node) => {
      node.geoX = null;
      node.geoY = null;
      node.geoLat = null;
      node.geoLon = null;
      // Prefer the company's actual HQ city; fall back to the country centroid.
      const city = lookupCompanyGeo(node.name);
      let lat = null;
      let lon = null;
      if (city) {
        lat = city.lat;
        lon = city.lon;
      } else {
        const base = COUNTRY_COORDS[String(node.hqCountry || "").trim().toLowerCase()];
        if (base) {
          lat = base.lat;
          lon = base.lon;
        }
      }
      if (lat === null) return;
      node.geoLat = lat;
      node.geoLon = lon;
      placed.push(node);
    });

    // Adaptive dense-region handling: nodes packed into one metro area (e.g.
    // Silicon Valley) get a slightly exaggerated ring spread around the true
    // location plus a smaller circle scale, so every company stays readable.
    const clusters = [];
    placed.forEach((node) => {
      const home = clusters.find((cluster) =>
        cluster.some(
          (member) =>
            Math.abs(member.geoLat - node.geoLat) < 3.0 && Math.abs(member.geoLon - node.geoLon) < 4.0
        )
      );
      if (home) home.push(node);
      else clusters.push([node]);
    });
    clusters.forEach((cluster) => {
      if (cluster.length === 1) {
        cluster[0].geoScale = 1;
        return;
      }
      const count = cluster.length;
      const centerLat = cluster.reduce((sum, n) => sum + n.geoLat, 0) / count;
      const centerLon = cluster.reduce((sum, n) => sum + n.geoLon, 0) / count;
      const ring = Math.min(1.6 + count * 0.9, 7.5); // degrees, exaggerated on purpose
      const scale = Math.max(0.55, 1 - 0.07 * (count - 1));
      [...cluster]
        .sort((a, b) => a.name.localeCompare(b.name))
        .forEach((node, index) => {
          // Start the ring pointing west so pairs spread east-west (reads better on a map).
          const angle = (index / count) * Math.PI * 2 + Math.PI;
          node.geoLat = Math.max(-84, Math.min(84, centerLat + Math.sin(angle) * ring * 0.6));
          node.geoLon = centerLon + Math.cos(angle) * ring;
          node.geoScale = scale;
        });
    });
    placed.forEach((node) => {
      node.geoX = (node.geoLon / 180) * 760;
      node.geoY = -(node.geoLat / 90) * 350;
    });

    // Park nodes without a known HQ (clusters, markets, resources) along the bottom.
    const unknown = nodes.filter((node) => node.geoX === null);
    unknown.forEach((node, index) => {
      node.geoX = -420 + (index % 7) * 140;
      node.geoY = 440 + Math.floor(index / 7) * 110;
      node.geoScale = 1;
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

  // Lay one stage out around its own origin; packStages then places the
  // measured zones so they can never overlap.
  function arrangeStage(items, stageName) {
    if (items.length === 1) {
      items[0].x = 0;
      items[0].y = 0;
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
      const x = (startCol + colIndex) * columnSpread;
      const vertical = stageName === "core" ? 96 : 104;
      const startRow = -(members.length - 1) / 2;
      members.forEach((item, rowIndex) => {
        item.x = x;
        item.y = (startRow + rowIndex) * vertical;
      });
    });
  }

  // Band packing: the value chain reads left→right in the middle row
  // (upstream → core → downstream → market), external actors sit above it,
  // resources below, anything else further down. Every zone is separated by
  // STAGE_GAP, which exceeds the lane box padding + label, so the drawn
  // category boxes never intersect no matter how crowded a stage gets.
  const MIDDLE_STAGES = ["upstream", "core", "downstream", "market"];
  const STAGE_GAP = 260;

  function packStages(byStage) {
    const boxes = new Map();
    byStage.forEach((items, stage) => {
      arrangeStage(items, stage);
      let minX = Infinity;
      let maxX = -Infinity;
      let minY = Infinity;
      let maxY = -Infinity;
      items.forEach((item) => {
        minX = Math.min(minX, item.x - 110);
        maxX = Math.max(maxX, item.x + 110);
        minY = Math.min(minY, item.y - 100);
        maxY = Math.max(maxY, item.y + 100);
      });
      boxes.set(stage, {items, minX, maxX, minY, maxY, width: maxX - minX, height: maxY - minY});
    });
    const shift = (box, dx, dy) => box.items.forEach((item) => {
      item.x += dx;
      item.y += dy;
    });

    // Middle band, centered on the origin.
    const middle = MIDDLE_STAGES.filter((stage) => boxes.has(stage));
    let cursor = 0;
    middle.forEach((stage) => {
      const box = boxes.get(stage);
      shift(box, cursor - box.minX, -(box.minY + box.maxY) / 2);
      cursor += box.width + STAGE_GAP;
    });
    const bandWidth = Math.max(0, cursor - STAGE_GAP);
    middle.forEach((stage) => shift(boxes.get(stage), -bandWidth / 2, 0));
    let bandTop = 0;
    let bandBottom = 0;
    middle.forEach((stage) => {
      const box = boxes.get(stage);
      bandTop = Math.min(bandTop, -box.height / 2);
      bandBottom = Math.max(bandBottom, box.height / 2);
    });

    // Stack a stage's zone above (dir -1) or below (dir +1) an edge, centered on x=0.
    const stack = (stage, edge, dir) => {
      const box = boxes.get(stage);
      if (!box) return edge;
      const centerY = edge + dir * (STAGE_GAP + box.height / 2);
      shift(box, -(box.minX + box.maxX) / 2, centerY - (box.minY + box.maxY) / 2);
      return centerY + dir * (box.height / 2);
    };
    stack("external", bandTop, -1);
    let lowEdge = stack("resource", bandBottom, +1);
    boxes.forEach((box, stage) => {
      if (MIDDLE_STAGES.includes(stage) || stage === "external" || stage === "resource") return;
      lowEdge = stack(stage, lowEdge, +1);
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
    // Positions are assigned by value-chain stage in packStages; keep that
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
        role: NODE_LABELS[type] || titleCase(type),
        type,
        stage,
        stageDetail: String(node.stage_detail || ""),
        members: Array.isArray(node.members) ? node.members : [],
        hqCountry: String(node.hq_country || "") || (type === "company" ? lookupCompanyCountry(node.label || node.id) : ""),
        importance: node.importance || "medium",
        color: NODE_COLORS[type] || NODE_COLORS.other,
        radius: radiusFor(type, isBottleneck),
        summary: String(node.summary || ""),
        isBottleneck,
        x: 0,
        y: 0,
      };
    });

    const byStage = new Map();
    for (const node of nodes) {
      const stage = node.stage || "other";
      if (!byStage.has(stage)) byStage.set(stage, []);
      byStage.get(stage).push(node);
    }
    packStages(byStage);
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
        label: edge.label || EDGE_LABELS[edge.relationship] || titleCase(edge.relationship || "other"),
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
        // round 0 is the initial shock — `|| idx+1` was eating the zero and
        // minting a second "round 1".
        number: typeof round.round_number === "number" ? round.round_number : roundIndex,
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
    // Attach each company's profile/positioning to its node so the detail
    // panel can say what the company actually is, not just its graph role.
    // Cached profiles sometimes carry inline citations; strip markdown links
    // and bare URLs — sources belong to the evidence tab, not the summary.
    const cleanProse = (text) => String(text || "")
      .replace(/\(\[[^\]]*\]\([^)]*\)\)/g, "")
      .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
      .replace(/\(?https?:\/\/\S+\)?/g, "")
      .replace(/\s{2,}/g, " ")
      .trim();
    const profileByName = {};
    for (const entry of result.company_results || []) {
      const simCompany = ((entry.simulation || {}).company || "").trim();
      if (!simCompany) continue;
      const profile = ((entry.context_bundle || {}).company_profile) || {};
      profileByName[simCompany] = {business: cleanProse(profile.business_model)};
    }
    for (const comp of ((result.comparison || {}).companies) || []) {
      const slot = profileByName[comp.company] = profileByName[comp.company] || {};
      slot.position = comp.strategic_position || "";
      slot.advantage = comp.main_advantage || "";
      slot.vulnerability = comp.main_vulnerability || "";
    }
    const normName = (text) => String(text || "").toLowerCase().replace(/[^a-z0-9가-힣]/g, "");
    nodes.forEach((node) => {
      if (node.type !== "company") return;
      const nodeKey = normName(node.name);
      if (!nodeKey) return;
      for (const [name, profile] of Object.entries(profileByName)) {
        const key = normName(name);
        if (key === nodeKey || key.startsWith(nodeKey) || nodeKey.startsWith(key)) {
          node.profile = profile;
          break;
        }
      }
    });

    const verdict = buildVerdict(result.round_simulation, nodes);
    const sim = result.round_simulation || {};
    // The closing market state reads as bullets, so split it into lines for the panel.
    const globalScenario = String(sim.final_market_state || "")
      .split(/\n|(?=- )/)
      .map((line) => line.replace(/^-\s*/, "").trim())
      .filter(Boolean)
      .slice(0, 6);
    return {
      verdict,
      globalScenario,
      winners: sim.winners || [],
      pressured: sim.losers_or_pressured_parties || [],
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

  // Shared company→domain map: the 종합 cards and the canvas nodes both draw
  // logos from it (favicon fetch, silent fallback to initials/plain nodes).
  window.EpersonaCompanyDomains = {
    "nvidia": "nvidia.com", "sk hynix": "skhynix.com", "samsung electronics": "samsung.com",
    "tsmc": "tsmc.com", "google": "google.com", "microsoft": "microsoft.com", "apple": "apple.com",
    "amd": "amd.com", "advanced micro devices": "amd.com", "micron": "micron.com",
    "micron technology": "micron.com", "intel": "intel.com", "asml": "asml.com",
    "amazon": "amazon.com", "meta": "meta.com", "alphabet": "abc.xyz", "qualcomm": "qualcomm.com",
    "broadcom": "broadcom.com", "tesla": "tesla.com", "toyota": "toyota.com",
    "hyundai": "hyundai.com", "현대차": "hyundai.com", "현대자동차": "hyundai.com",
    "lg전자": "lge.co.kr", "포스코": "posco.co.kr", "셀트리온": "celltrion.com",
    "celltrion": "celltrion.com", "삼성바이오로직스": "samsungbiologics.com",
    "samsung biologics": "samsungbiologics.com", "pfizer": "pfizer.com", "novartis": "novartis.com",
    "maersk": "maersk.com", "qatarenergy": "qatarenergy.qa", "saudi aramco": "aramco.com",
    "exxon mobil": "exxonmobil.com", "shell": "shell.com", "chevron": "chevron.com",
    "hapag-lloyd": "hapag-lloyd.com", "verizon": "verizon.com", "sk telecom": "sktelecom.com",
    "sandisk": "sandisk.com", "western digital": "westerndigital.com", "kioxia": "kioxia.com",
    "삼성전자": "samsung.com", "엔비디아": "nvidia.com", "마이크론": "micron.com",
    "인텔": "intel.com", "구글": "google.com", "애플": "apple.com",
    "마이크로소프트": "microsoft.com", "아마존": "amazon.com", "테슬라": "tesla.com",
    "도요타": "toyota.com", "토요타": "toyota.com",
  };

  // Canvas labels are clipped ("Samsung Elec"), so exact lookup is not enough:
  // fall back to prefix matching in either direction for names of real length.
  window.EpersonaResolveCompanyDomain = function (name) {
    const domains = window.EpersonaCompanyDomains;
    const key = String(name || "").toLowerCase().trim();
    if (!key) return null;
    if (domains[key]) return domains[key];
    if (key.length >= 5) {
      for (const known of Object.keys(domains)) {
        if (known.startsWith(key) || key.startsWith(known)) return domains[known];
      }
    }
    return null;
  };

  window.EpersonaValueChainAdapter = {
    build,
    normalize,
  };
})();
