(function () {
  "use strict";

  function escapeHtml(value) {
    return String(value || "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      "\"": "&quot;",
      "'": "&#39;",
    }[char]));
  }

  function createValueChainCanvas(options) {
    const canvas = options.canvas;
    const empty = options.empty;
    const detail = options.detail;
    const overview = options.overview;
    const scenarioDetail = options.scenarioDetail;
    const summary = options.summary;
    const scenarioBar = options.scenarioBar;
    const legend = options.legend;
    const roundTitle = options.roundTitle;
    const roundLog = options.roundLog;
    const autoButton = options.autoButton;
    const panelTabs = options.panelTabs;
    const ctx = canvas.getContext("2d");
    let data = null;
    let companiesOnly = false;
    let viewMode = "chain"; // chain | map | globe
    let globeTheta = 0;
    const GLOBE_RADIUS = 400;
    const GLOBE_TILT = 0.42;
    let particles = [];
    let bubbles = [];
    let activeNodeIds = [];
    let activeEdgeKeys = [];
    let selectedNodeId = "";
    let activeScenarioKey = "";
    let activePanel = "overview";
    let currentRoundIndex = -1;
    let autoPlayTimer = null;
    let autoPlaying = false;
    let animationStarted = false;
    let lastFrame = performance.now();
    let camera = {x: 0, y: 0, zoom: 1, targetX: 0, targetY: 0, targetZoom: 1};
    let dragging = false;
    let dragStart = {x: 0, y: 0, cameraX: 0, cameraY: 0};

    function syncCanvasSize() {
      const rect = canvas.getBoundingClientRect();
      const scale = window.devicePixelRatio || 1;
      const width = Math.max(1, Math.floor(rect.width * scale));
      const height = Math.max(1, Math.floor(rect.height * scale));
      if (canvas.width !== width) canvas.width = width;
      if (canvas.height !== height) canvas.height = height;
      ctx.setTransform(scale, 0, 0, scale, 0, 0);
      return rect;
    }

    function resize() {
      syncCanvasSize();
      fitView();
    }

    function fitView() {
      if (!data || !data.nodes.length) return;
      const rect = syncCanvasSize();
      if (rect.width < 2 || rect.height < 2) return;
      const shown = visibleNodes();
      if (!shown.length) return;
      const xs = shown.map((node) => node.x);
      const ys = shown.map((node) => node.y);
      const minX = Math.min(...xs) - 180;
      const maxX = Math.max(...xs) + 180;
      const minY = Math.min(...ys) - 160;
      const maxY = Math.max(...ys) + 160;
      const zoomX = rect.width / Math.max(1, maxX - minX);
      const zoomY = rect.height / Math.max(1, maxY - minY);
      camera.targetZoom = Math.max(0.42, Math.min(1.35, Math.min(zoomX, zoomY)));
      const centerX = (minX + maxX) / 2;
      const centerY = (minY + maxY) / 2;
      camera.targetX = rect.width / 2 - centerX * camera.targetZoom;
      camera.targetY = rect.height / 2 - centerY * camera.targetZoom;
      if (camera.zoom === 1 && camera.x === 0 && camera.y === 0) {
        camera.zoom = camera.targetZoom;
        camera.x = camera.targetX;
        camera.y = camera.targetY;
      }
    }

    function worldPoint(clientX, clientY) {
      const rect = canvas.getBoundingClientRect();
      return {
        x: (clientX - rect.left - camera.x) / camera.zoom,
        y: (clientY - rect.top - camera.y) / camera.zoom,
      };
    }

    function nodeById(id) {
      return data && data.nodes.find((node) => node.id === id);
    }

    function isNodeVisible(node) {
      if (!companiesOnly) return true;
      // Companies-only view keeps company/cluster actors plus active bottlenecks.
      return node.type === "company" || node.isBottleneck;
    }

    function visibleNodes() {
      return data ? data.nodes.filter(isNodeVisible) : [];
    }

    function edgeEndpoint(edge, side) {
      return nodeById(side === "from" ? edge.from : edge.to);
    }

    function setPanel(name) {
      activePanel = name || "overview";
      if (!panelTabs) return;
      panelTabs.querySelectorAll("[data-panel]").forEach((button) => {
        button.classList.toggle("active", button.dataset.panel === activePanel);
      });
      const root = panelTabs.closest(".value-chain-panel");
      if (!root) return;
      root.querySelectorAll("[data-panel-section]").forEach((section) => {
        section.classList.toggle("active", section.dataset.panelSection === activePanel);
      });
    }

    function clear(message) {
      data = null;
      particles = [];
      bubbles = [];
      activeNodeIds = [];
      activeEdgeKeys = [];
      selectedNodeId = "";
      currentRoundIndex = -1;
      stopAutoPlay();
      setPanel("overview");
      empty.textContent = message || "Run a multi-company comparison to render an AI-generated value chain.";
      empty.style.display = "grid";
      detail.innerHTML = "<div class=\"value-chain-panel-title\">Node Detail</div><p>Select a node after rendering.</p>";
      if (overview) overview.innerHTML = "<div class=\"value-chain-panel-title\">Overview</div><p>No value chain loaded.</p>";
      if (scenarioDetail) scenarioDetail.innerHTML = "<div class=\"value-chain-panel-title\">Scenario</div><p>No scenario loaded.</p>";
      summary.innerHTML = "No value chain loaded.";
      scenarioBar.innerHTML = "";
      if (legend) legend.innerHTML = "";
      roundTitle.textContent = "No round loaded.";
      roundLog.innerHTML = "";
    }

    function load(nextData) {
      data = nextData;
      particles = [];
      bubbles = [];
      activeNodeIds = [];
      activeEdgeKeys = [];
      selectedNodeId = "";
      activeScenarioKey = "";
      currentRoundIndex = -1;
      stopAutoPlay();
      setPanel("overview");
      empty.style.display = "none";
      renderSummary();
      renderScenarios();
      renderLegend();
      renderOverview();
      renderScenarioDetail();
      renderNodeDetail();
      renderRoundLog();
      fitView();
      window.setTimeout(resize, 60);
      startAnimation();
    }

    function renderSummary() {
      if (!data) return;
      const headline = data.verdict && data.verdict.headline
        ? `<p style="color:#facc15;font-weight:700;margin-top:6px">${escapeHtml(data.verdict.headline)}</p>`
        : "";
      summary.innerHTML = `
        <div class="value-chain-panel-title">AI Value Chain</div>
        <p>${escapeHtml(data.eventSummary || "No event summary returned.")}</p>
        ${headline}
        <div class="value-chain-metrics">
          <span>${data.nodes.length} nodes</span>
          <span>${data.edges.length} edges</span>
          <span>${data.rounds.length} rounds</span>
          <span>${Math.round((data.confidence || 0) * 100)}% confidence</span>
        </div>
      `;
    }

    function renderLegend() {
      if (!legend) return;
      if (!data || !data.legend) {
        legend.innerHTML = "";
        return;
      }
      const usedTypes = new Set(data.nodes.map((node) => node.type));
      const usedRelationships = new Set(data.edges.map((edge) => edge.relationship));
      const nodeItems = (data.legend.nodeTypes || []).filter((item) => usedTypes.has(item.key));
      const relationshipItems = (data.legend.relationships || []).filter((item) => usedRelationships.has(item.key));
      legend.innerHTML = `
        <div class="value-chain-list-title">Legend</div>
        <div class="value-chain-legend-row">
          ${nodeItems.map((item) => legendItem(item)).join("")}
        </div>
        <div class="value-chain-legend-row">
          ${relationshipItems.map((item) => legendItem(item)).join("")}
        </div>
      `;
    }

    function legendItem(item) {
      return `
        <span class="value-chain-legend-item">
          <i style="background:${escapeHtml(item.color)}"></i>${escapeHtml(item.label)}
        </span>
      `;
    }

    function renderScenarios() {
      if (!data || !data.scenarios.length) {
        scenarioBar.innerHTML = "<span class=\"value-chain-muted\">No scenario branches returned.</span>";
        return;
      }
      scenarioBar.innerHTML = data.scenarios.map((scenario) => `
        <button type="button" class="value-chain-chip ${scenario.key === activeScenarioKey ? "active" : ""}" data-scenario="${escapeHtml(scenario.key)}">
          ${escapeHtml(scenario.label)}
        </button>
      `).join("");
      scenarioBar.querySelectorAll("button").forEach((button) => {
        button.onclick = () => selectScenario(button.dataset.scenario);
      });
    }

    function selectScenario(key) {
      activeScenarioKey = activeScenarioKey === key ? "" : key;
      renderScenarios();
      renderScenarioDetail();
      setPanel("scenario");
    }

    function renderOverview() {
      if (!data) return;
      if (!overview) return;
      const outlooks = (data.verdict && data.verdict.outlooks) || [];
      const outlookHtml = outlooks.length
        ? `
        <div class="value-chain-list-title">Actor Outlooks</div>
        <ul>${outlooks.map((item) => `
          <li>
            <span style="color:${escapeHtml(item.color)};font-weight:700">${escapeHtml(item.arrow)}</span>
            <strong>${escapeHtml(item.actor)}</strong>${item.isSelected ? " ★" : ""}
            <span class="value-chain-muted">(${escapeHtml(item.conviction)}${item.horizon ? `, ${escapeHtml(item.horizon)}` : ""})</span><br>
            ${escapeHtml(item.rationale)}
          </li>`).join("")}
        </ul>
        <div class="value-chain-muted" style="font-size:11px">Scenario-based directional view, not investment advice.</div>`
        : "";
      overview.innerHTML = `
        <div class="value-chain-panel-title">Overview</div>
        ${outlookHtml}
        ${listSection("Bottlenecks", data.bottlenecks)}
        ${listSection("Leverage Shifts", data.leverageShifts)}
        ${listSection("Unknowns", data.unknowns)}
      `;
    }

    function renderScenarioDetail() {
      if (!data || !scenarioDetail) return;
      const scenario = data.scenarios.find((item) => item.key === activeScenarioKey);
      if (scenario) {
        scenarioDetail.innerHTML = `
          <div class="value-chain-panel-title">${escapeHtml(scenario.name)}</div>
          <p><strong>Probability:</strong> ${escapeHtml(scenario.probability || "-")}</p>
          <p>${escapeHtml(scenario.coreAssumption)}</p>
          ${listSection("Trigger Conditions", scenario.triggerConditions)}
          ${listSection("Market Implications", scenario.marketImplications)}
          ${listSection("Early Indicators", scenario.earlyIndicators)}
        `;
        return;
      }
      scenarioDetail.innerHTML = `
        <div class="value-chain-panel-title">Scenario</div>
        <p>Select Base, Upside, Downside, or Shock to inspect a branch.</p>
      `;
    }

    function renderNodeDetail() {
      if (!data) return;
      const node = nodeById(selectedNodeId);
      if (!node) {
        detail.innerHTML = `
          <div class="value-chain-panel-title">Node Detail</div>
          <p>Select a node to inspect its AI-generated role and relationship context.</p>
        `;
        return;
      }
      const related = data.edges.filter((edge) => edge.from === node.id || edge.to === node.id);
      const outlookHtml = node.outlook
        ? `<p><span style="color:${escapeHtml(node.outlook.color)};font-weight:700">${escapeHtml(node.outlook.arrow)} ${escapeHtml(node.outlook.label)}</span>
           <span class="value-chain-muted">(${escapeHtml(node.outlook.conviction)}${node.outlook.horizon ? `, ${escapeHtml(node.outlook.horizon)}` : ""})</span><br>
           ${escapeHtml(node.outlook.rationale)}</p>`
        : "";
      detail.innerHTML = `
        <div class="value-chain-panel-title">${escapeHtml(node.name)}</div>
        <p><strong>${escapeHtml(node.role)}</strong>${node.isBottleneck ? " · Bottleneck" : ""}</p>
        ${outlookHtml}
        <div class="value-chain-metrics">
          <span>stage: ${escapeHtml(node.stageDetail || node.stage || "other")}</span>
          <span>importance: ${escapeHtml(node.importance || "medium")}</span>
          ${node.hqCountry ? `<span>HQ: ${escapeHtml(node.hqCountry)}</span>` : ""}
        </div>
        <p>${escapeHtml(node.summary)}</p>
        ${listSection("Representative Companies", node.members)}
        ${listSection("Related Edges", related.map((edge) => `${edge.from} ${edge.label} ${edge.to} (${edge.valueFlow || "other"})`))}
      `;
    }

    function listSection(title, items) {
      const clean = (items || []).filter(Boolean);
      if (!clean.length) return "";
      return `
        <div class="value-chain-list-title">${escapeHtml(title)}</div>
        <ul>${clean.slice(0, 6).map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>
      `;
    }

    function renderRoundLog() {
      if (!data || currentRoundIndex < 0 || !data.rounds[currentRoundIndex]) {
        roundTitle.textContent = data && data.rounds.length ? "Round playback ready." : "No round loaded.";
        roundLog.innerHTML = data && data.rounds.length
          ? "<div class=\"value-chain-muted\">Use Play Round to animate AI-generated actions.</div>"
          : "";
        return;
      }
      const round = data.rounds[currentRoundIndex];
      roundTitle.textContent = `Round ${round.number}: ${round.title}`;
      roundLog.innerHTML = round.actions.map((action) => `
        <div class="value-chain-log-item">
          <strong>${escapeHtml(action.actor)}</strong>
          <span>${escapeHtml(action.text)}</span>
          <em>${escapeHtml(action.rationale)}</em>
          ${(action.internalMoves || []).map((move) => `
            <span style="display:block;color:#facc15;font-size:11px;margin-top:2px">⚙ ${escapeHtml(move)}</span>`).join("")}
          ${(action.publicMessages || []).map((message) => `
            <span style="display:block;color:#7dd3fc;font-size:11px;margin-top:2px">✉ → ${escapeHtml(message.to)}: ${escapeHtml(message.message)}</span>`).join("")}
        </div>
      `).join("");
    }

    function playRound(index) {
      if (!data || !data.rounds.length) return;
      currentRoundIndex = typeof index === "number" ? index : (currentRoundIndex + 1) % data.rounds.length;
      const round = data.rounds[currentRoundIndex];
      activeNodeIds = [];
      activeEdgeKeys = [];
      bubbles = [];
      for (const action of round.actions) {
        if (!action.actorId) continue;
        const node = nodeById(action.actorId);
        if (!node) continue;
        activeNodeIds.push(node.id);
        bubbles.push({
          x: node.x,
          y: node.y - node.radius - 24,
          text: action.text,
          color: node.color,
          opacity: 1,
          life: 7.5,
        });
        const targets = action.targets.length ? action.targets : connectedTargets(node.id);
        targets.slice(0, 3).forEach((targetId) => {
          activeEdgeKeys.push(edgeKey(node.id, targetId));
          launchParticles(node.id, targetId, node.color);
        });
        // Directed public messages fly as light-blue particles to their recipients.
        (action.publicMessages || []).forEach((message) => {
          if (!message.targetId) return;
          activeEdgeKeys.push(edgeKey(node.id, message.targetId));
          launchParticles(node.id, message.targetId, "#7dd3fc");
        });
      }
      focusActiveNodes();
      renderRoundLog();
      setPanel("round");
    }

    function startAutoPlay() {
      if (!data || !data.rounds.length) return;
      stopAutoPlay();
      autoPlaying = true;
      if (autoButton) autoButton.textContent = "Pause";
      playRound(currentRoundIndex < 0 ? 0 : currentRoundIndex);
      autoPlayTimer = window.setInterval(() => playRound(), 7600);
    }

    function stopAutoPlay() {
      if (autoPlayTimer) window.clearInterval(autoPlayTimer);
      autoPlayTimer = null;
      autoPlaying = false;
      if (autoButton) autoButton.textContent = "Auto Play";
    }

    function toggleAutoPlay() {
      if (autoPlaying) {
        stopAutoPlay();
      } else {
        startAutoPlay();
      }
    }

    function connectedTargets(nodeId) {
      return data.edges
        .filter((edge) => edge.from === nodeId || edge.to === nodeId)
        .map((edge) => edge.from === nodeId ? edge.to : edge.from);
    }

    function edgeKey(a, b) {
      return `${a}→${b}`;
    }

    function isActiveEdge(edge) {
      return activeEdgeKeys.includes(edgeKey(edge.from, edge.to))
        || activeEdgeKeys.includes(edgeKey(edge.to, edge.from))
        || activeNodeIds.includes(edge.from)
        || activeNodeIds.includes(edge.to);
    }

    function launchParticles(fromId, toId, color) {
      const from = nodeById(fromId);
      const to = nodeById(toId);
      if (!from || !to) return;
      for (let i = 0; i < 3; i += 1) {
        particles.push({
          fromX: from.x,
          fromY: from.y,
          toX: to.x,
          toY: to.y,
          color,
          progress: Math.random() * 0.18,
          speed: 0.18 + Math.random() * 0.22,
          offset: (Math.random() - 0.5) * 18,
        });
      }
    }

    function focusActiveNodes() {
      if (!activeNodeIds.length) return;
      const rect = canvas.getBoundingClientRect();
      const activeNodes = activeNodeIds.map(nodeById).filter(Boolean);
      const avgX = activeNodes.reduce((sum, node) => sum + node.x, 0) / activeNodes.length;
      const avgY = activeNodes.reduce((sum, node) => sum + node.y, 0) / activeNodes.length;
      camera.targetZoom = Math.max(camera.targetZoom, 0.9);
      camera.targetX = rect.width / 2 - avgX * camera.targetZoom;
      camera.targetY = rect.height / 2 - avgY * camera.targetZoom;
    }

    function update(dt) {
      camera.x += (camera.targetX - camera.x) * 0.12;
      camera.y += (camera.targetY - camera.y) * 0.12;
      camera.zoom += (camera.targetZoom - camera.zoom) * 0.12;
      if (viewMode === "globe") {
        globeTheta += dt * 0.1;
        updateGlobePositions();
      }
      particles = particles.filter((particle) => {
        particle.progress += particle.speed * dt;
        return particle.progress < 1;
      });
      bubbles = bubbles.filter((bubble) => {
        bubble.life -= dt;
        if (bubble.life < 0.6) bubble.opacity = Math.max(0, bubble.life / 0.6);
        return bubble.life > 0;
      });
    }

    function draw() {
      const rect = canvas.getBoundingClientRect();
      ctx.clearRect(0, 0, rect.width, rect.height);
      ctx.fillStyle = "#050508";
      ctx.fillRect(0, 0, rect.width, rect.height);
      drawGrid(rect);
      if (!data) return;
      ctx.save();
      ctx.translate(camera.x, camera.y);
      ctx.scale(camera.zoom, camera.zoom);
      if (viewMode === "map") {
        drawWorldBackdrop();
      } else if (viewMode === "globe") {
        drawGlobeBackdrop();
      } else {
        drawStageLanes();
      }
      drawEdges();
      drawParticles();
      drawNodes();
      drawBubbles();
      ctx.restore();
    }

    // ---- 3D globe -------------------------------------------------------
    function globeProject(lat, lon) {
      const la = (lat * Math.PI) / 180;
      const lo = (lon * Math.PI) / 180 + globeTheta;
      const X = Math.cos(la) * Math.sin(lo);
      const Y = Math.sin(la);
      const Z = Math.cos(la) * Math.cos(lo);
      const Y2 = Y * Math.cos(GLOBE_TILT) - Z * Math.sin(GLOBE_TILT);
      const Z2 = Y * Math.sin(GLOBE_TILT) + Z * Math.cos(GLOBE_TILT);
      return {x: GLOBE_RADIUS * X, y: -GLOBE_RADIUS * Y2, depth: Z2};
    }

    function updateGlobePositions() {
      if (!data) return;
      let parked = 0;
      data.nodes.forEach((node) => {
        if (node.geoLat === null || node.geoLat === undefined) {
          node.x = -420 + (parked % 7) * 150;
          node.y = GLOBE_RADIUS + 130 + Math.floor(parked / 7) * 105;
          node.depth = 1;
          parked += 1;
          return;
        }
        const point = globeProject(node.geoLat, node.geoLon);
        node.x = point.x;
        node.y = point.y;
        node.depth = point.depth;
      });
    }

    function strokeGeoPolyline(points, frontStyle, backStyle, width) {
      let previous = null;
      points.forEach((point) => {
        if (previous) {
          ctx.strokeStyle = point.depth > 0 && previous.depth > 0 ? frontStyle : backStyle;
          ctx.lineWidth = width;
          ctx.beginPath();
          ctx.moveTo(previous.x, previous.y);
          ctx.lineTo(point.x, point.y);
          ctx.stroke();
        }
        previous = point;
      });
    }

    function drawGlobeBackdrop() {
      ctx.save();
      // starfield (deterministic)
      ctx.fillStyle = "rgba(229,237,247,0.35)";
      for (let i = 0; i < 90; i += 1) {
        const sx = Math.sin(i * 12.9898) * 43758.5453;
        const sy = Math.sin(i * 78.233) * 12543.123;
        const x = ((sx - Math.floor(sx)) - 0.5) * 2400;
        const y = ((sy - Math.floor(sy)) - 0.5) * 1500;
        if (Math.sqrt(x * x + y * y) < GLOBE_RADIUS + 60) continue;
        ctx.globalAlpha = 0.12 + ((i * 37) % 10) / 40;
        ctx.fillRect(x, y, 2, 2);
      }
      ctx.globalAlpha = 1;
      // sphere body with soft 3D shading
      const gradient = ctx.createRadialGradient(-GLOBE_RADIUS * 0.35, -GLOBE_RADIUS * 0.4, GLOBE_RADIUS * 0.1, 0, 0, GLOBE_RADIUS);
      gradient.addColorStop(0, "rgba(37,66,110,0.85)");
      gradient.addColorStop(0.65, "rgba(14,26,48,0.92)");
      gradient.addColorStop(1, "rgba(5,9,18,0.98)");
      ctx.fillStyle = gradient;
      ctx.shadowColor = "rgba(56,189,248,0.5)";
      ctx.shadowBlur = 46;
      ctx.beginPath();
      ctx.arc(0, 0, GLOBE_RADIUS, 0, Math.PI * 2);
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.strokeStyle = "rgba(125,211,252,0.4)";
      ctx.lineWidth = 1.6;
      ctx.stroke();
      // graticule rotating with the globe
      for (let lat = -60; lat <= 60; lat += 30) {
        const points = [];
        for (let lon = -180; lon <= 180; lon += 6) points.push(globeProject(lat, lon));
        strokeGeoPolyline(points, "rgba(125,211,252,0.22)", "rgba(125,211,252,0.05)", 1);
      }
      for (let lon = -180; lon < 180; lon += 30) {
        const points = [];
        for (let lat = -85; lat <= 85; lat += 5) points.push(globeProject(lat, lon));
        strokeGeoPolyline(points, "rgba(125,211,252,0.18)", "rgba(125,211,252,0.045)", 1);
      }
      // stylized continent outlines
      WORLD_CONTINENTS.forEach((blob) => {
        const rxDeg = (blob.rx / 760) * 180;
        const ryDeg = (blob.ry / 350) * 90;
        const points = [];
        for (let t = 0; t <= 40; t += 1) {
          const angle = (t / 40) * Math.PI * 2;
          const lat = Math.max(-85, Math.min(85, blob.lat + Math.sin(angle) * ryDeg));
          const lon = blob.lon + Math.cos(angle) * rxDeg;
          points.push(globeProject(lat, lon));
        }
        strokeGeoPolyline(points, "rgba(148,163,184,0.35)", "rgba(148,163,184,0.06)", 1.3);
      });
      ctx.fillStyle = "rgba(229,237,247,0.35)";
      ctx.font = "bold 12px Consolas, monospace";
      ctx.textAlign = "left";
      ctx.fillText("3D GLOBE MODE — rotating by HQ location", -GLOBE_RADIUS - 60, -GLOBE_RADIUS - 40);
      ctx.restore();
    }

    const STAGE_LANE_LABELS = {
      upstream: "UPSTREAM",
      resource: "RESOURCES / CAPACITY",
      core: "CORE",
      downstream: "DOWNSTREAM",
      market: "END MARKET",
      external: "REGULATORS / EXTERNAL",
      other: "OTHER",
    };
    const STAGE_LANE_ORDER = ["upstream", "core", "downstream", "market", "external", "resource", "other"];

    function drawStageLanes() {
      if (!data) return;
      const byStage = new Map();
      visibleNodes().forEach((node) => {
        const stage = node.stage || "other";
        if (!byStage.has(stage)) byStage.set(stage, []);
        byStage.get(stage).push(node);
      });
      STAGE_LANE_ORDER.forEach((stage) => {
        const nodes = byStage.get(stage);
        if (!nodes || !nodes.length) return;
        const xs = nodes.map((node) => node.x);
        const ys = nodes.map((node) => node.y);
        const pad = 96;
        const x = Math.min(...xs) - pad;
        const width = Math.max(...xs) - Math.min(...xs) + pad * 2;
        const y = Math.min(...ys) - pad - 24;
        const height = Math.max(...ys) - Math.min(...ys) + pad * 2 + 24;
        ctx.save();
        ctx.fillStyle = "rgba(255,255,255,0.028)";
        ctx.strokeStyle = "rgba(255,255,255,0.07)";
        ctx.lineWidth = 1;
        roundedRect(ctx, x, y, width, height, 18);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "rgba(229,237,247,0.5)";
        ctx.font = "bold 12px Consolas, monospace";
        ctx.textAlign = "left";
        ctx.fillText(STAGE_LANE_LABELS[stage] || stage.toUpperCase(), x + 14, y + 20);
        ctx.restore();
      });
      // Flow arrow along the top: upstream -> market reading direction.
      const lanes = ["upstream", "core", "downstream", "market"].filter((stage) => byStage.has(stage));
      if (lanes.length >= 2) {
        const first = byStage.get(lanes[0]);
        const last = byStage.get(lanes[lanes.length - 1]);
        const y = Math.min(...visibleNodes().map((node) => node.y)) - 190;
        const x1 = Math.min(...first.map((node) => node.x));
        const x2 = Math.max(...last.map((node) => node.x));
        ctx.save();
        ctx.strokeStyle = "rgba(56,189,248,0.35)";
        ctx.fillStyle = "rgba(56,189,248,0.35)";
        ctx.lineWidth = 2;
        ctx.setLineDash([8, 7]);
        ctx.beginPath();
        ctx.moveTo(x1, y);
        ctx.lineTo(x2, y);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.beginPath();
        ctx.moveTo(x2 + 14, y);
        ctx.lineTo(x2 - 2, y - 7);
        ctx.lineTo(x2 - 2, y + 7);
        ctx.closePath();
        ctx.fill();
        ctx.font = "bold 11px Consolas, monospace";
        ctx.textAlign = "center";
        ctx.fillText("VALUE CHAIN FLOW", (x1 + x2) / 2, y - 10);
        ctx.restore();
      }
    }

    // Stylized equirectangular world for the geography mode: graticule plus soft
    // continent blobs (deliberately low-fi; nodes carry the real information).
    const WORLD_CONTINENTS = [
      {lat: 47, lon: -100, rx: 250, ry: 140, rot: -0.15},
      {lat: -14, lon: -60, rx: 105, ry: 165, rot: 0.22},
      {lat: 52, lon: 18, rx: 125, ry: 78, rot: 0},
      {lat: 4, lon: 20, rx: 130, ry: 175, rot: 0},
      {lat: 46, lon: 90, rx: 290, ry: 150, rot: 0},
      {lat: 14, lon: 77, rx: 70, ry: 85, rot: 0},
      {lat: -25, lon: 135, rx: 105, ry: 72, rot: 0},
    ];

    function worldPointFromGeo(lat, lon) {
      return {x: (lon / 180) * 760, y: -(lat / 90) * 350};
    }

    function drawWorldBackdrop() {
      ctx.save();
      // graticule
      ctx.strokeStyle = "rgba(56,189,248,0.08)";
      ctx.lineWidth = 1;
      for (let lon = -180; lon <= 180; lon += 30) {
        const a = worldPointFromGeo(85, lon);
        const b = worldPointFromGeo(-85, lon);
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.stroke();
      }
      for (let lat = -60; lat <= 80; lat += 30) {
        const a = worldPointFromGeo(lat, -180);
        const b = worldPointFromGeo(lat, 180);
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.stroke();
      }
      // continents
      WORLD_CONTINENTS.forEach((blob) => {
        const center = worldPointFromGeo(blob.lat, blob.lon);
        ctx.save();
        ctx.translate(center.x, center.y);
        ctx.rotate(blob.rot);
        ctx.fillStyle = "rgba(148,163,184,0.09)";
        ctx.strokeStyle = "rgba(148,163,184,0.14)";
        ctx.beginPath();
        ctx.ellipse(0, 0, blob.rx, blob.ry, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.restore();
      });
      ctx.fillStyle = "rgba(229,237,247,0.35)";
      ctx.font = "bold 12px Consolas, monospace";
      ctx.textAlign = "left";
      ctx.fillText("WORLD MAP MODE — nodes placed by HQ country", -740, -400);
      ctx.restore();
    }

    function drawGrid(rect) {
      ctx.save();
      ctx.strokeStyle = "rgba(255,255,255,0.035)";
      ctx.lineWidth = 1;
      const spacing = 56;
      for (let x = (camera.x % spacing); x < rect.width; x += spacing) {
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, rect.height);
        ctx.stroke();
      }
      for (let y = (camera.y % spacing); y < rect.height; y += spacing) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(rect.width, y);
        ctx.stroke();
      }
      ctx.restore();
    }

    function drawEdges() {
      data.edges.forEach((edge) => {
        const from = edgeEndpoint(edge, "from");
        const to = edgeEndpoint(edge, "to");
        if (!from || !to) return;
        if (!isNodeVisible(from) || !isNodeVisible(to)) return;
        if (viewMode === "globe" && ((from.depth ?? 1) <= 0 || (to.depth ?? 1) <= 0)) return;
        const active = isActiveEdge(edge);
        ctx.strokeStyle = active ? edge.color : "rgba(255,255,255,0.13)";
        ctx.lineWidth = active ? edge.width + 1.3 : edge.width;
        ctx.beginPath();
        const dx = to.x - from.x;
        ctx.moveTo(from.x, from.y);
        ctx.bezierCurveTo(from.x + dx * 0.5, from.y, from.x + dx * 0.5, to.y, to.x, to.y);
        ctx.stroke();
        drawArrowHead(from, to, edge, active);
        if (camera.zoom > 0.65) {
          ctx.fillStyle = active ? edge.color : "rgba(255,255,255,0.42)";
          ctx.font = "9px Consolas, monospace";
          ctx.textAlign = "center";
          ctx.fillText(edge.label, (from.x + to.x) / 2, (from.y + to.y) / 2 - 8);
        }
      });
    }

    function drawArrowHead(from, to, edge, active) {
      if (edge.direction === "two_way") return;
      const angle = Math.atan2(to.y - from.y, to.x - from.x);
      const size = active ? 10 : 7;
      const tx = to.x - Math.cos(angle) * (to.radius + 6);
      const ty = to.y - Math.sin(angle) * (to.radius + 6);
      ctx.save();
      ctx.translate(tx, ty);
      ctx.rotate(angle);
      ctx.fillStyle = active ? edge.color : "rgba(255,255,255,0.22)";
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(-size, -size * 0.55);
      ctx.lineTo(-size, size * 0.55);
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    }

    function drawParticles() {
      particles.forEach((particle) => {
        const t = particle.progress;
        const x = particle.fromX + (particle.toX - particle.fromX) * t;
        const y = particle.fromY + (particle.toY - particle.fromY) * t + particle.offset * Math.sin(t * Math.PI);
        ctx.fillStyle = particle.color;
        ctx.shadowColor = particle.color;
        ctx.shadowBlur = 12;
        ctx.beginPath();
        ctx.arc(x, y, 3.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.shadowBlur = 0;
      });
    }

    function drawNodes() {
      let nodes = visibleNodes();
      if (viewMode === "globe") {
        nodes = [...nodes].sort((a, b) => (a.depth ?? 1) - (b.depth ?? 1));
      }
      nodes.forEach((node) => {
        const active = activeNodeIds.includes(node.id);
        const selected = selectedNodeId === node.id;
        const outlook = node.outlook;
        const backSide = viewMode === "globe" && (node.depth ?? 1) <= 0;
        const depthScale = viewMode === "globe" && node.depth !== undefined
          ? 0.72 + 0.28 * ((node.depth + 1) / 2)
          : 1;
        ctx.save();
        ctx.translate(node.x, node.y);
        ctx.scale(depthScale, depthScale);
        if (backSide) ctx.globalAlpha = 0.16;
        ctx.shadowColor = outlook ? outlook.color : node.color;
        ctx.shadowBlur = outlook ? 26 : node.isBottleneck || active || selected ? 24 : 0;
        ctx.fillStyle = "rgba(12,17,27,0.96)";
        ctx.strokeStyle = outlook
          ? outlook.color
          : node.isBottleneck || active || selected ? node.color : "rgba(255,255,255,0.22)";
        ctx.lineWidth = outlook ? 4.5 : node.isBottleneck || selected ? 4 : active ? 3 : 1.4;
        ctx.beginPath();
        ctx.arc(0, 0, node.radius, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.shadowBlur = 0;
        ctx.strokeStyle = node.color;
        ctx.globalAlpha = 0.5;
        ctx.beginPath();
        ctx.arc(0, 0, node.radius - 8, 0, Math.PI * 2);
        ctx.stroke();
        ctx.globalAlpha = 1;
        ctx.textAlign = "center";
        ctx.fillStyle = "#ffffff";
        ctx.font = "bold 13px Segoe UI, Arial";
        ctx.fillText(node.name, 0, -2);
        ctx.fillStyle = node.color;
        ctx.font = "bold 8px Consolas, monospace";
        ctx.fillText(node.role.toUpperCase(), 0, 16);
        if (outlook) {
          ctx.fillStyle = outlook.color;
          ctx.font = "bold 13px Segoe UI, Arial";
          ctx.fillText(outlook.arrow, 0, node.isBottleneck ? node.radius + 22 : -node.radius - 12);
        }
        if (viewMode !== "chain" && node.hqCountry && (node.depth === undefined || node.depth > 0)) {
          ctx.fillStyle = "rgba(229,237,247,0.55)";
          ctx.font = "9px Consolas, monospace";
          ctx.fillText(node.hqCountry.toUpperCase(), 0, node.radius + 14);
        }
        if (node.isBottleneck) {
          ctx.fillStyle = "#fca5a5";
          ctx.font = "bold 9px Consolas, monospace";
          ctx.fillText("BOTTLENECK", 0, -node.radius - 12);
        }
        ctx.restore();
      });
    }

    function drawBubbles() {
      bubbles.forEach((bubble) => {
        const width = 250;
        const lines = wrapText(bubble.text, width - 24);
        const height = lines.length * 17 + 24;
        const x = bubble.x - width / 2;
        const y = bubble.y - height;
        ctx.save();
        ctx.globalAlpha = bubble.opacity;
        ctx.shadowColor = bubble.color;
        ctx.shadowBlur = 12;
        ctx.fillStyle = "rgba(5,8,13,0.96)";
        ctx.strokeStyle = bubble.color;
        ctx.lineWidth = 1.4;
        roundedRect(ctx, x, y, width, height, 10);
        ctx.fill();
        ctx.stroke();
        ctx.shadowBlur = 0;
        ctx.fillStyle = "#e5edf7";
        ctx.font = "11.5px Segoe UI, Arial";
        ctx.textAlign = "left";
        lines.forEach((line, index) => ctx.fillText(line, x + 12, y + 20 + index * 17));
        ctx.restore();
      });
    }

    function wrapText(text, maxWidth) {
      const words = String(text || "").split(/\s+/);
      const lines = [];
      let line = "";
      ctx.font = "11.5px Segoe UI, Arial";
      words.forEach((word) => {
        const test = `${line} ${word}`.trim();
        if (ctx.measureText(test).width > maxWidth && line) {
          lines.push(line);
          line = word;
        } else {
          line = test;
        }
      });
      if (line) lines.push(line);
      return lines.slice(0, 5);
    }

    function roundedRect(context, x, y, width, height, radius) {
      context.beginPath();
      context.moveTo(x + radius, y);
      context.arcTo(x + width, y, x + width, y + height, radius);
      context.arcTo(x + width, y + height, x, y + height, radius);
      context.arcTo(x, y + height, x, y, radius);
      context.arcTo(x, y, x + width, y, radius);
      context.closePath();
    }

    function animationLoop(now) {
      const dt = Math.min(0.05, (now - lastFrame) / 1000);
      lastFrame = now;
      update(dt);
      draw();
      requestAnimationFrame(animationLoop);
    }

    function startAnimation() {
      if (animationStarted) return;
      animationStarted = true;
      lastFrame = performance.now();
      requestAnimationFrame(animationLoop);
    }

    canvas.addEventListener("mousedown", (event) => {
      dragging = true;
      dragStart = {x: event.clientX, y: event.clientY, cameraX: camera.targetX, cameraY: camera.targetY};
    });

    window.addEventListener("mouseup", () => {
      dragging = false;
    });

    window.addEventListener("mousemove", (event) => {
      if (!dragging) return;
      camera.targetX = dragStart.cameraX + event.clientX - dragStart.x;
      camera.targetY = dragStart.cameraY + event.clientY - dragStart.y;
    });

    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      const before = worldPoint(event.clientX, event.clientY);
      const factor = event.deltaY < 0 ? 1.12 : 0.89;
      camera.targetZoom = Math.max(0.35, Math.min(2.4, camera.targetZoom * factor));
      const rect = canvas.getBoundingClientRect();
      camera.targetX = event.clientX - rect.left - before.x * camera.targetZoom;
      camera.targetY = event.clientY - rect.top - before.y * camera.targetZoom;
    }, {passive: false});

    canvas.addEventListener("click", (event) => {
      if (!data || dragging) return;
      const point = worldPoint(event.clientX, event.clientY);
      const hit = [...visibleNodes()]
        .filter((node) => viewMode !== "globe" || (node.depth ?? 1) > 0)
        .reverse()
        .find((node) => {
          const dx = point.x - node.x;
          const dy = point.y - node.y;
          return Math.sqrt(dx * dx + dy * dy) <= node.radius;
        });
      selectedNodeId = hit ? hit.id : "";
      renderNodeDetail();
      if (hit) setPanel("node");
    });

    window.addEventListener("resize", resize);
    if (panelTabs) {
      panelTabs.querySelectorAll("[data-panel]").forEach((button) => {
        button.onclick = () => setPanel(button.dataset.panel);
      });
    }
    resize();
    clear();

    return {
      load,
      clear,
      playRound,
      fitView,
      toggleCompaniesOnly: () => {
        companiesOnly = !companiesOnly;
        fitView();
        return companiesOnly;
      },
      cycleViewMode: () => {
        viewMode = viewMode === "chain" ? "map" : viewMode === "map" ? "globe" : "chain";
        if (data) {
          data.nodes.forEach((node) => {
            node.depth = undefined;
            if (viewMode === "map") {
              node.x = node.geoX;
              node.y = node.geoY;
            } else if (viewMode === "chain") {
              node.x = node.chainX;
              node.y = node.chainY;
            }
          });
          if (viewMode === "globe") updateGlobePositions();
          particles = [];
          bubbles = [];
        }
        fitView();
        return viewMode;
      },
      nextRound: () => playRound(),
      toggleAutoPlay,
      resetPlayback: () => {
        stopAutoPlay();
        activeNodeIds = [];
        activeEdgeKeys = [];
        bubbles = [];
        particles = [];
        currentRoundIndex = -1;
        renderRoundLog();
        fitView();
      },
    };
  }

  window.EpersonaValueChainCanvas = {
    create: createValueChainCanvas,
  };
})();
