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

  // First sentence only, capped at limit — bubbles are headlines, not paragraphs.
  function oneLineSummary(text, limit) {
    const value = String(text || "").trim();
    let cut = value.length;
    ["다. ", ". ", "! ", "? "].forEach((mark) => {
      const idx = value.indexOf(mark);
      if (idx >= 0 && idx + mark.length - 1 < cut) cut = idx + mark.length - 1;
    });
    return clipBubbleText(value.slice(0, cut), limit);
  }

  // Cut at a sentence end (or a word boundary) so bubble text never stops mid-word.
  function clipBubbleText(text, limit) {
    const value = String(text || "").trim();
    if (value.length <= limit) return value;
    const head = value.slice(0, limit);
    let cut = -1;
    ["다. ", ". ", "! ", "? "].forEach((mark) => {
      const idx = head.lastIndexOf(mark);
      if (idx >= 0 && idx + mark.length - 1 > cut) cut = idx + mark.length - 1;
    });
    if (cut >= limit * 0.35) return head.slice(0, cut).trim();
    const space = head.lastIndexOf(" ");
    return (space > limit * 0.5 ? head.slice(0, space) : head).trim() + "…";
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
    const onRoundChange = options.onRoundChange || null;
    const panelTabs = options.panelTabs;
    const ctx = canvas.getContext("2d");
    let data = null;
    let companiesOnly = false;
    let viewMode = "chain"; // chain | map | globe
    let globeTheta = 0;
    let globeThetaTarget = null; // playback: rotate the acting company to face front
    let globeSpinPauseUntil = 0;
    const GLOBE_RADIUS = 400;
    const GLOBE_TILT = 0.42;
    let flows = [];
    let flashes = [];
    let bubbles = [];
    let beats = [];
    let roundClock = 0;
    let beatsActivated = 0;
    const BEAT_SECONDS = 4.5; // one actor's move per beat, paced for reading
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
    let dragMoved = false;
    let hoveredNodeId = "";
    // Gray-lane gist labels get world-space hitboxes (rebuilt every frame);
    // hovering one opens the full sentence as a tooltip.
    let hoveredFlowKey = "";
    let flowLabelBoxes = [];
    let dragStart = {x: 0, y: 0, cameraX: 0, cameraY: 0};

    function applyViewMode(mode) {
      viewMode = mode === "map" || mode === "globe" ? mode : "chain";
      globeThetaTarget = null;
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
      }
      fitView();
    }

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
      const mobileChain = typeof window !== "undefined" && window.innerWidth <= 640 && viewMode === "chain";
      // Phones benefit from a closer default: the graph is immediately
      // readable, while the wider 0.25–6x gesture range still lets users pull
      // back for the entire network. Desktop keeps its established fit.
      const fitZoom = Math.min(zoomX, zoomY) * (mobileChain ? 1.18 : 1);
      camera.targetZoom = Math.max(mobileChain ? 0.5 : 0.42, Math.min(mobileChain ? 1.6 : 1.35, fitZoom));
      const centerX = (minX + maxX) / 2;
      const centerY = (minY + maxY) / 2;
      const focus = playbackFocusPoint(rect);
      camera.targetX = focus.x - centerX * camera.targetZoom;
      camera.targetY = focus.y - centerY * camera.targetZoom;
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

    function minimumZoom() {
      return typeof window !== "undefined" && window.innerWidth <= 640 ? 0.25 : 0.35;
    }

    function maximumZoom() {
      return typeof window !== "undefined" && window.innerWidth <= 640 ? 6 : 2.4;
    }

    // Playback should center actors in the part of the canvas the user can
    // actually see. On phones the round chips occupy the top and the wrapped
    // controls occupy a sizeable strip at the bottom; rect.height / 2 puts an
    // actor visually too low even when the camera math is otherwise correct.
    function playbackFocusPoint(rect) {
      const point = {x: rect.width / 2, y: rect.height / 2};
      if (typeof window === "undefined" || window.innerWidth > 640 || !canvas.parentElement) {
        return point;
      }
      const stage = canvas.parentElement;
      const roundJumper = stage.querySelector && stage.querySelector(".round-jumper");
      const controls = stage.querySelector && stage.querySelector(".value-chain-controls");
      let usableTop = rect.top;
      let usableBottom = rect.bottom;
      if (roundJumper && typeof roundJumper.getBoundingClientRect === "function") {
        const box = roundJumper.getBoundingClientRect();
        if (box.height > 0 && box.bottom > rect.top && box.top < rect.bottom) {
          usableTop = Math.max(usableTop, box.bottom + 12);
        }
      }
      if (controls && typeof controls.getBoundingClientRect === "function") {
        const box = controls.getBoundingClientRect();
        if (box.height > 0 && box.bottom > rect.top && box.top < rect.bottom) {
          usableBottom = Math.min(usableBottom, box.top - 12);
        }
      }
      // Keep the mathematical center when overlays leave too little room or
      // a browser reports a transient zero/invalid layout during rotation.
      if (usableBottom - usableTop >= 80) {
        point.y = (usableTop + usableBottom) / 2 - rect.top;
      }
      return point;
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
      // A node selection belongs to the whole inspector, not just the 노드 tab.
      // When the user changes tabs, keep the selection and reveal the matching
      // row in that tab (or its top when this actor has no matching row).
      const selected = nodeById(selectedNodeId);
      if (selected) scrollActivePanelToNode(selected);
    }

    function clear(message) {
      data = null;
      flows = [];
      flashes = [];
      bubbles = [];
      beats = [];
      roundClock = 0;
      beatsActivated = 0;
      activeNodeIds = [];
      activeEdgeKeys = [];
      selectedNodeId = "";
      currentRoundIndex = -1;
      stopAutoPlay();
      setPanel("overview");
      empty.textContent = message || "여러 기업 비교를 실행하면 AI 가치사슬이 그려집니다.";
      empty.style.display = "grid";
      detail.innerHTML = "<div class=\"value-chain-panel-title\">노드 상세</div><p>렌더링 후 노드를 선택하세요.</p>";
      if (overview) overview.innerHTML = "<div class=\"value-chain-panel-title\">개요</div><p>가치사슬이 아직 없습니다.</p>";
      if (scenarioDetail) scenarioDetail.innerHTML = "<div class=\"value-chain-panel-title\">시나리오</div><p>시나리오가 아직 없습니다.</p>";
      summary.innerHTML = "가치사슬이 아직 없습니다.";
      scenarioBar.innerHTML = "";
      if (legend) legend.innerHTML = "";
      roundTitle.textContent = "라운드 없음";
      roundLog.innerHTML = "";
    }

    function load(nextData) {
      data = nextData;
      flows = [];
      flashes = [];
      bubbles = [];
      beats = [];
      roundClock = 0;
      beatsActivated = 0;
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
        ? `<p style="color:#f2f4f7;font-weight:700;margin-top:6px">${escapeHtml(data.verdict.headline)}</p>`
        : "";
      summary.innerHTML = `
        <div class="value-chain-panel-title">AI 가치사슬</div>
        <p>${escapeHtml(data.eventSummary || "이벤트 요약이 없습니다.")}</p>
        ${headline}
        <div class="value-chain-metrics">
          <span>노드 ${data.nodes.length}</span>
          <span>연결 ${data.edges.length}</span>
          <span>라운드 ${data.rounds.length}</span>
          <span>확신도 ${Math.round((data.confidence || 0) * 100)}%</span>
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
        <div class="value-chain-list-title">범례</div>
        <div class="value-chain-legend-row">
          ${nodeItems.map((item) => legendItem(item)).join("")}
        </div>
        <div class="value-chain-legend-row">
          ${relationshipItems.map((item) => legendItem(item)).join("")}
        </div>
        <div class="value-chain-list-title" style="margin-top:8px">라운드 영향 흐름</div>
        <div class="value-chain-legend-row">
          ${legendItem({color: "#f87171", label: "압박·제약"})}
          ${legendItem({color: "#fb923c", label: "경쟁"})}
          ${legendItem({color: "#4ade80", label: "공급·협력"})}
          ${legendItem({color: "#facc15", label: "규제"})}
          ${legendItem({color: "#60a5fa", label: "의존"})}
          ${legendItem({color: "#7dd3fc", label: "공개 메시지"})}
          ${legendItem({color: "#94a3b8", label: "관계도에 없던 상대에게 둔 수"})}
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
        scenarioBar.innerHTML = "<span class=\"value-chain-muted\">시나리오 분기가 없습니다.</span>";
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
        <div class="value-chain-list-title">액터 전망</div>
        <ul>${outlooks.map((item) => `
          <li${item.nodeId ? ` data-node="${escapeHtml(item.nodeId)}"` : ""}>
            <span style="color:${escapeHtml(item.color)};font-weight:700">${escapeHtml(item.arrow)}</span>
            <strong>${escapeHtml(item.actor)}</strong>${item.isSelected ? " ★" : ""}
            <span class="value-chain-muted">(${escapeHtml(item.conviction)}${item.horizon ? `, ${escapeHtml(item.horizon)}` : ""})</span><br>
            ${escapeHtml(item.rationale)}
          </li>`).join("")}
        </ul>
        <div class="value-chain-muted" style="font-size:11px">시나리오 기반 방향성 판단이며 투자 조언이 아닙니다.</div>`
        : "";
      const scenarioLines = data.globalScenario || [];
      const winners = (data.winners || []).slice(0, 4);
      const pressured = (data.pressured || []).slice(0, 4);
      const globalHtml = scenarioLines.length
        ? `
        <div class="value-chain-list-title">글로벌 시나리오</div>
        <ul>${scenarioLines.map((line) => `<li>${escapeHtml(line)}</li>`).join("")}</ul>
        ${winners.length || pressured.length ? `
        <div class="value-chain-metrics" style="margin-top:4px">
          ${winners.length ? `<span style="color:#f87171">▲ ${escapeHtml(winners.join(", "))}</span>` : ""}
          ${pressured.length ? `<span style="color:#60a5fa">▼ ${escapeHtml(pressured.join(", "))}</span>` : ""}
        </div>` : ""}`
        : "";
      overview.innerHTML = `
        <div class="value-chain-panel-title">개요</div>
        ${globalHtml}
        ${outlookHtml}
        ${listSection("병목", data.bottlenecks)}
        ${listSection("협상력 이동", data.leverageShifts)}
        ${listSection("미확인 요소", data.unknowns)}
      `;
    }

    // Which company node does an impact sentence belong to? Impacts start
    // with the company's name, so prefix-match against company nodes.
    function nodeForImpactText(text) {
      const normalized = String(text || "").toLowerCase().replace(/[^a-z0-9가-힣]/g, "");
      let best = null;
      for (const node of data.nodes) {
        if (node.type !== "company") continue;
        const key = String(node.name || "").toLowerCase().replace(/[^a-z0-9가-힣]/g, "");
        if (key && normalized.startsWith(key) && (!best || key.length > best.key.length)) {
          best = {node, key};
        }
      }
      return best ? best.node : null;
    }

    function selectCompanyById(nodeId, focusStage) {
      const node = nodeById(nodeId);
      if (!node) return;
      selectedNodeId = node.id;
      renderNodeDetail();
      renderScenarioDetail();
      if (focusStage) focusNodeOnStage(node);
      scrollActivePanelToNode(node);
    }

    function renderScenarioDetail() {
      if (!data || !scenarioDetail) return;
      const scenario = data.scenarios.find((item) => item.key === activeScenarioKey);
      if (scenario) {
        const impacts = (scenario.companyImpacts || []).slice(0, 8);
        const impactsHtml = impacts.length
          ? `
            <div class="value-chain-list-title">기업별 영향 <span class="value-chain-muted" style="font-weight:400">— 누르면 가치사슬에서 강조</span></div>
            <div class="vc-impacts">${impacts.map((text) => {
              const node = nodeForImpactText(text);
              const isSelected = node && node.id === selectedNodeId;
              return `<div class="vc-impact${isSelected ? " sel" : ""}"${node ? ` data-node="${escapeHtml(node.id)}"` : ""}>${escapeHtml(text)}</div>`;
            }).join("")}</div>`
          : "";
        scenarioDetail.innerHTML = `
          <div class="value-chain-panel-title">${escapeHtml(scenario.name)}</div>
          <p><strong>확률:</strong> ${escapeHtml(scenario.probability || "-")}</p>
          <p>${escapeHtml(scenario.coreAssumption)}</p>
          ${impactsHtml}
          ${listSection("발동 조건", scenario.triggerConditions)}
          ${listSection("시장 영향", scenario.marketImplications)}
          ${listSection("조기 신호", scenario.earlyIndicators)}
        `;
        scenarioDetail.querySelectorAll(".vc-impact[data-node]").forEach((row) => {
          row.onclick = () => selectCompanyById(row.dataset.node);
        });
        return;
      }
      scenarioDetail.innerHTML = `
        <div class="value-chain-panel-title">시나리오</div>
        <p>기준·긍정·부정·외부 충격 분기를 선택하면 상세가 표시됩니다.</p>
      `;
    }

    function renderNodeDetail() {
      if (!data) return;
      const node = nodeById(selectedNodeId);
      if (!node) {
        detail.innerHTML = `
          <div class="value-chain-panel-title">노드 상세</div>
          <p>노드를 클릭하면 AI가 부여한 역할과 관계가 표시됩니다.</p>
        `;
        return;
      }
      const related = data.edges.filter((edge) => edge.from === node.id || edge.to === node.id);
      const outlookHtml = node.outlook
        ? `<p><span style="color:${escapeHtml(node.outlook.color)};font-weight:700">${escapeHtml(node.outlook.arrow)} ${escapeHtml(node.outlook.label)}</span>
           <span class="value-chain-muted">(${escapeHtml(node.outlook.conviction)}${node.outlook.horizon ? `, ${escapeHtml(node.outlook.horizon)}` : ""})</span><br>
           ${escapeHtml(node.outlook.rationale)}</p>`
        : "";
      let roundHtml = "";
      if (currentRoundIndex >= 0 && data.rounds[currentRoundIndex]) {
        const round = data.rounds[currentRoundIndex];
        const action = round.actions.find((item) => item.actorId === node.id);
        if (action) {
          roundHtml = `
            <div class="value-chain-list-title">라운드 ${round.number} 행동</div>
            <p>${escapeHtml(action.text)}</p>
            ${(action.publicMessages || []).map((message) =>
              `<p style="color:#7dd3fc;font-size:12px">✉ → <strong>${escapeHtml(message.to)}</strong> “${escapeHtml(message.message)}”</p>`).join("")}
            ${action.rationale ? `<p style="color:#94a3b8;font-size:12px">${escapeHtml(action.rationale)}</p>` : ""}
          `;
        }
      }
      const profile = node.profile || {};
      const profileHtml = (profile.business || profile.position)
        ? `
          <div class="value-chain-list-title">기업 개요</div>
          ${profile.business ? `<p>${escapeHtml(profile.business)}</p>` : ""}
          ${profile.position ? `<p class="value-chain-muted">${escapeHtml(profile.position)}</p>` : ""}
          ${profile.advantage ? `<p><span style="color:#4ade80">강점</span> ${escapeHtml(profile.advantage)}</p>` : ""}
          ${profile.vulnerability ? `<p><span style="color:#fca5a5">약점</span> ${escapeHtml(profile.vulnerability)}</p>` : ""}
        `
        : "";
      detail.innerHTML = `
        <div class="value-chain-panel-title">${escapeHtml(node.name)}</div>
        <p><strong>${escapeHtml(node.role)}</strong>${node.isBottleneck ? " · 병목" : ""}</p>
        ${profileHtml}
        ${roundHtml}
        ${outlookHtml}
        <div class="value-chain-metrics">
          <span>단계: ${escapeHtml(node.stageDetail || node.stage || "other")}</span>
          <span>중요도: ${escapeHtml(node.importance || "medium")}</span>
          ${node.hqCountry ? `<span>본사: ${escapeHtml(node.hqCountry)}</span>` : ""}
        </div>
        <p>${escapeHtml(node.summary)}</p>
        ${listSection("대표 기업", node.members)}
        ${listSection("관련 연결", related.map((edge) => `${edge.from} ${edge.label} ${edge.to} (${edge.valueFlow || "other"})`))}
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
        roundTitle.textContent = data && data.rounds.length ? "라운드 재생 준비 완료" : "라운드 없음";
        roundLog.innerHTML = data && data.rounds.length
          ? "<div class=\"value-chain-muted\">라운드 재생을 누르면 AI 행동이 순서대로 표시됩니다.</div>"
          : "";
        return;
      }
      const round = data.rounds[currentRoundIndex];
      roundTitle.textContent = round.number === 0
        ? `초기 충격: ${round.title}`
        : `라운드 ${round.number}: ${round.title}`;
      const clampText = (text, limit) => {
        const value = String(text || "");
        return value.length > limit ? `${value.slice(0, limit - 1)}…` : value;
      };
      roundLog.innerHTML = round.actions.map((action) => `
        <div class="value-chain-log-item" data-actor="${escapeHtml(action.actor)}"${action.actorId ? ` data-node="${escapeHtml(action.actorId)}" role="button" tabindex="0"` : ""}>
          <strong>${escapeHtml(action.actor)}</strong>
          <span>${escapeHtml(clampText(action.text, 220))}</span>
          ${(action.publicMessages || []).map((message) => `
            <span style="display:block;color:#c6ccd4;font-size:11.5px;margin-top:4px;padding-left:8px;border-left:2px solid rgba(125,211,252,0.5)">✉ <strong>→ ${escapeHtml(message.to)}</strong> “${escapeHtml(clampText(message.message, 160))}”</span>`).join("")}
          ${(action.internalMoves || []).slice(0, 2).map((move) => `
            <span style="display:block;color:#9aa3ad;font-size:11px;margin-top:2px;opacity:0.9">⚙ ${escapeHtml(clampText(move, 120))}</span>`).join("")}
          <em title="${escapeHtml(action.rationale)}">${escapeHtml(clampText(action.rationale, 170))}</em>
        </div>
      `).join("");
      roundLog.querySelectorAll(".value-chain-log-item[data-node]").forEach((row) => {
        // Round cards are navigation, not a request to leave the Round tab.
        // Select/highlight the actor and bring its canvas node into view while
        // preserving whichever inspector tab the user chose.
        row.onclick = () => selectCompanyById(row.dataset.node, true);
        row.onkeydown = (event) => {
          if (event.key !== "Enter" && event.key !== " ") return;
          event.preventDefault();
          row.click();
        };
      });
    }

    function playRound(index) {
      if (!data || !data.rounds.length) return;
      currentRoundIndex = typeof index === "number" ? index : (currentRoundIndex + 1) % data.rounds.length;
      const round = data.rounds[currentRoundIndex];
      activeNodeIds = [];
      activeEdgeKeys = [];
      bubbles = [];
      flows = [];
      flashes = [];
      beats = [];
      roundClock = 0;
      beatsActivated = 0;
      for (const action of round.actions) {
        if (!action.actorId) continue;
        const node = nodeById(action.actorId);
        if (!node) continue;
        const beatIndex = beats.length;
        // Self-targets are internal moves (already listed as ⚙ in the log);
        // an arrow from a node to itself is meaningless on stage.
        beats.push({
          actorId: node.id,
          actorName: action.actor,
          targets: (action.targets.length ? action.targets : connectedTargets(node.id))
            .filter((targetId) => targetId !== node.id)
            .slice(0, 3),
          messages: (action.publicMessages || [])
            .filter((message) => message.targetId && message.targetId !== node.id),
          // Carried by no-edge (gray) lanes as their mid-lane label: those
          // lanes have no relationship name underneath to explain them.
          gist: oneLineSummary(action.text, 46),
          gistFull: oneLineSummary(action.text, 240),
        });
        // Headline per beat (full first sentence); click the node for details.
        // Anchored by node id so it follows the node in map/globe modes.
        bubbles.push({
          nodeId: node.id,
          text: oneLineSummary(action.text, 110),
          color: node.color,
          opacity: 1,
          life: BEAT_SECONDS - 0.4,
          delay: beatIndex * BEAT_SECONDS,
        });
      }
      // Whole-board zoom for the entire round; beats pan the actor to center.
      fitView();
      renderRoundLog();
      if (onRoundChange) onRoundChange(currentRoundIndex, data.rounds.length);
      if (selectedNodeId) renderNodeDetail();
      else setPanel("round");
      // Jumping mid-autoplay: the pending timer was sized for the old round,
      // so re-schedule against this one. playRound is the ONLY rescheduler:
      // timer callbacks just call playRound, otherwise a fired (stale) timer
      // id makes this guard AND the callback both schedule — the orphaned
      // timer can never be cleared and rounds start advancing on their own.
      if (autoPlaying) {
        if (autoPlayTimer) window.clearTimeout(autoPlayTimer);
        scheduleNextRound();
      }
    }

    // Influence flows are colored by the relationship they travel on, so the
    // animation itself says whether a move is pressure, supply, or regulation.
    function addFlow(fromId, toId, beatIndex, isMessage, gist, gistFull) {
      if (fromId === toId) return;
      if (!nodeById(fromId) || !nodeById(toId)) return;
      // One flow per directed lane: stacking a new dash on an old trail (or an
      // action and a message in the same beat) just smears into noise.
      const existing = flows.find((flow) => flow.fromId === fromId && flow.toId === toId);
      if (existing) {
        if (existing.beatIndex === beatIndex) return; // action wins over message
        flows = flows.filter((flow) => flow !== existing);
      }
      const edge = data.edges.find((item) =>
        (item.from === fromId && item.to === toId) || (item.from === toId && item.to === fromId));
      // Action flows inherit the lane's relationship colour (one palette with
      // the edges); a lane with no permanent edge falls back to neutral gray,
      // never to a colour that already means something.
      const color = isMessage ? "#7dd3fc" : (edge && edge.color) || "#94a3b8";
      // Gray lanes (no permanent edge) carry the action gist as their label —
      // there is no relationship name underneath to say what happened.
      const label = !isMessage && !edge ? (gist || "") : "";
      const full = label ? (gistFull || "") : "";
      flows.push({fromId, toId, color, beatIndex, isMessage, dashOffset: 0, label, full});
    }

    function activateBeat(index) {
      const beat = beats[index];
      if (!beat) return;
      // Beat-scoped, not accumulated: the previous beat's rings and bright
      // edges hand the stage over. Its flows stay as faint trails. The actor
      // AND its targets light up — a hit both sends and lands.
      activeNodeIds = [
        beat.actorId,
        ...beat.targets,
        ...beat.messages.map((message) => message.targetId),
      ];
      activeEdgeKeys = [];
      beat.targets.forEach((targetId) => {
        activeEdgeKeys.push(edgeKey(beat.actorId, targetId));
        addFlow(beat.actorId, targetId, index, false, beat.gist, beat.gistFull);
        flashes.push({nodeId: targetId, t: 0});
      });
      beat.messages.forEach((message) => {
        activeEdgeKeys.push(edgeKey(beat.actorId, message.targetId));
        addFlow(beat.actorId, message.targetId, index, true);
        flashes.push({nodeId: message.targetId, t: 0});
      });
      scrollRoundLogTo(beat.actorName, beat.actorId, false);
      // Camera rule for every mode: zoom stays at the whole-board scale and
      // the acting node moves to dead center. On the globe the sphere itself
      // rotates the actor to face front; elsewhere the camera pans.
      focusNodeOnStage(nodeById(beat.actorId));
    }

    function panelScroller() {
      return roundLog && roundLog.closest
        ? roundLog.closest(".value-chain-panel-body")
        : null;
    }

    function scrollPanelToTop() {
      const scroller = panelScroller();
      if (!scroller) return;
      if (typeof scroller.scrollTo === "function") {
        scroller.scrollTo({top: 0, behavior: "smooth"});
      } else {
        scroller.scrollTop = 0;
      }
    }

    function scrollPanelToRow(row, focusClass) {
      const scroller = panelScroller();
      if (!row || !scroller
        || typeof row.getBoundingClientRect !== "function"
        || typeof scroller.getBoundingClientRect !== "function") return false;
      const rowRect = row.getBoundingClientRect();
      const viewportRect = scroller.getBoundingClientRect();
      if (rowRect.height <= 0 || viewportRect.height <= 0) return false;
      // Put the selected company close to the top rather than merely exposing
      // its bottom edge; long mobile cards are much easier to read this way.
      const top = Math.max(0, scroller.scrollTop + rowRect.top - viewportRect.top - 8);
      if (typeof scroller.scrollTo === "function") {
        scroller.scrollTo({top, behavior: "smooth"});
      } else {
        scroller.scrollTop = top;
      }
      if (focusClass && row.classList) {
        row.classList.add(focusClass);
        window.setTimeout(() => row.classList.remove(focusClass), 3000);
      }
      return true;
    }

    function rowForNode(container, nodeId) {
      if (!container || !nodeId) return null;
      const rows = container.querySelectorAll ? container.querySelectorAll("[data-node]") : [];
      for (const row of rows) {
        if (row.dataset.node === nodeId) return row;
      }
      return null;
    }

    // Keep the round log in step with the stage: scroll the acting company's
    // entry into view and flag it briefly. A direct node selection asks for a
    // top fallback; playback does not, so an absent actor never jerks the panel.
    function scrollRoundLogTo(actorName, nodeId, fallbackToTop) {
      if (!roundLog) return false;
      const rows = roundLog.querySelectorAll("[data-actor]");
      for (const row of rows) {
        if ((nodeId && row.dataset.node === nodeId) || row.dataset.actor === actorName) {
          return scrollPanelToRow(row, "log-focus");
        }
      }
      if (fallbackToTop) scrollPanelToTop();
      return false;
    }

    function scrollActivePanelToNode(node) {
      if (!node) return;
      if (activePanel === "round") {
        scrollRoundLogTo(node.name, node.id, true);
        return;
      }
      if (activePanel === "scenario") {
        if (!scrollPanelToRow(rowForNode(scenarioDetail, node.id), "panel-focus")) scrollPanelToTop();
        return;
      }
      if (activePanel === "overview") {
        if (!scrollPanelToRow(rowForNode(overview, node.id), "panel-focus")) scrollPanelToTop();
        return;
      }
      // Node detail is rebuilt with the selected company at its beginning.
      scrollPanelToTop();
    }

    function currentBeatIndex() {
      return beats.length ? Math.floor(roundClock / BEAT_SECONDS) : -1;
    }

    function beatsPlaying() {
      const index = currentBeatIndex();
      return index >= 0 && index < beats.length;
    }

    // While a beat is playing, only its actor and targets stay bright.
    function spotlightSet() {
      const index = currentBeatIndex();
      if (index < 0 || index >= beats.length) return null;
      const beat = beats[index];
      return new Set([beat.actorId, ...beat.targets, ...beat.messages.map((message) => message.targetId)]);
    }

    // A selected node keeps itself, its graph neighbors, and anything it
    // exchanged flows with this round bright; the rest of the map dims.
    function relatedSet(nodeId) {
      const set = new Set([nodeId]);
      data.edges.forEach((edge) => {
        if (edge.from === nodeId) set.add(edge.to);
        if (edge.to === nodeId) set.add(edge.from);
      });
      flows.forEach((flow) => {
        if (flow.fromId === nodeId) set.add(flow.toId);
        if (flow.toId === nodeId) set.add(flow.fromId);
      });
      return set;
    }

    function scheduleNextRound() {
      // Wait for every beat of the current round plus a reading pause.
      const duration = Math.max(7.6, beats.length * BEAT_SECONDS + 3) * 1000;
      autoPlayTimer = window.setTimeout(() => {
        autoPlayTimer = null;
        playRound(); // reschedules itself while autoPlaying
      }, duration);
    }

    function startAutoPlay() {
      if (!data || !data.rounds.length) return;
      stopAutoPlay();
      autoPlaying = true;
      if (autoButton) autoButton.textContent = "일시정지";
      playRound(currentRoundIndex < 0 ? 0 : currentRoundIndex); // schedules the next round
    }

    function stopAutoPlay() {
      if (autoPlayTimer) window.clearTimeout(autoPlayTimer);
      autoPlayTimer = null;
      autoPlaying = false;
      if (autoButton) autoButton.textContent = "자동 재생";
    }

    function toggleAutoPlay() {
      if (autoPlaying) {
        stopAutoPlay();
      } else {
        startAutoPlay();
      }
    }

    // "전개 건너뛰기": land the current round on its finished state — every
    // lane recorded as a trail, the round log fully written, stage dark,
    // camera back on the whole board — without sitting through the
    // remaining beats and bubbles.
    function finishCurrentRound() {
      while (beatsActivated < beats.length) {
        activateBeat(beatsActivated);
        beatsActivated += 1;
      }
      roundClock = beats.length * BEAT_SECONDS + 0.01;
      bubbles = [];
      flashes = [];
      activeNodeIds = [];
      activeEdgeKeys = [];
      globeThetaTarget = null;
      fitView();
      return !beatsPlaying();
    }

    function skipBeats() {
      // This button means "finish this round now", not "fast-forward the
      // whole simulation". Theater mode starts in autoplay, so pause it first
      // and leave the completed current round on screen for the user.
      if (autoPlaying) stopAutoPlay();
      if (!beats.length || !beatsPlaying()) return;
      finishCurrentRound();
    }

    // Round chips are navigation controls. Stop any autoplay and materialize
    // every beat immediately so the selected round opens as a static result.
    function showRoundComplete(index) {
      stopAutoPlay();
      playRound(index);
      return finishCurrentRound();
    }

    function connectedTargets(nodeId) {
      return data.edges
        .filter((edge) => edge.from === nodeId || edge.to === nodeId)
        .map((edge) => edge.from === nodeId ? edge.to : edge.from);
    }

    function edgeKey(a, b) {
      return `${a}→${b}`;
    }

    // Only the beat's actual lanes (actor↔target pairs) light up. "Touches an
    // active node" is NOT enough: hub participants (NVIDIA, SK hynix…) carry
    // 5-8 permanent edges each, and colouring them all turns the stage into
    // spaghetti with bright lines running into non-participant (dark) nodes.
    function isActiveEdge(edge) {
      return activeEdgeKeys.includes(edgeKey(edge.from, edge.to))
        || activeEdgeKeys.includes(edgeKey(edge.to, edge.from));
    }

    // Center a set of nodes without touching the zoom level.
    function panToNodes(ids) {
      const nodes = ids.map(nodeById).filter(Boolean);
      if (!nodes.length) return;
      const rect = canvas.getBoundingClientRect();
      if (rect.width < 2) return;
      const cx = nodes.reduce((sum, node) => sum + node.x, 0) / nodes.length;
      const cy = nodes.reduce((sum, node) => sum + node.y, 0) / nodes.length;
      const focus = playbackFocusPoint(rect);
      camera.targetX = focus.x - cx * camera.targetZoom;
      camera.targetY = focus.y - cy * camera.targetZoom;
    }

    function focusNodeOnStage(node) {
      if (!node) return;
      if (viewMode === "globe" && node.geoLat !== null && node.geoLat !== undefined) {
        globeThetaTarget = -node.geoLon * Math.PI / 180;
        // Where the actor will sit once the rotation lands (front: lon = 0).
        const latitude = (node.geoLat * Math.PI) / 180;
        const finalY = -GLOBE_RADIUS * (
          Math.sin(latitude) * Math.cos(GLOBE_TILT)
          - Math.cos(latitude) * Math.sin(GLOBE_TILT)
        );
        const rect = canvas.getBoundingClientRect();
        if (rect.width >= 2) {
          const focus = playbackFocusPoint(rect);
          camera.targetX = focus.x;
          camera.targetY = focus.y - finalY * camera.targetZoom;
        }
        return;
      }
      panToNodes([node.id]);
    }



    function update(dt) {
      camera.x += (camera.targetX - camera.x) * 0.12;
      camera.y += (camera.targetY - camera.y) * 0.12;
      camera.zoom += (camera.targetZoom - camera.zoom) * 0.12;
      if (viewMode === "globe") {
        // Auto-spin resumes a moment after the user stops dragging.
        // The globe holds still while a round plays — except to swing the
        // acting company around to face the viewer.
        if (globeThetaTarget !== null && !dragging) {
          const diff = Math.atan2(
            Math.sin(globeThetaTarget - globeTheta),
            Math.cos(globeThetaTarget - globeTheta)
          );
          globeTheta += diff * Math.min(1, dt * 5);
          if (Math.abs(diff) < 0.01) globeTheta = globeThetaTarget;
        } else if (!dragging && !beatsPlaying() && performance.now() > globeSpinPauseUntil) {
          globeTheta += dt * 0.1;
        }
        updateGlobePositions();
      }
      if (beats.length) {
        roundClock += dt;
        while (beatsActivated < beats.length && roundClock >= beatsActivated * BEAT_SECONDS) {
          activateBeat(beatsActivated);
          beatsActivated += 1;
        }
        // After the last beat, the stage goes dark again: only the faint flow
        // trails remain as this round's record, and the camera pulls back to
        // show the whole board.
        if (!beatsPlaying() && beatsActivated >= beats.length && activeNodeIds.length) {
          activeNodeIds = [];
          activeEdgeKeys = [];
          globeThetaTarget = null;
          fitView();
        }
      }
      flows.forEach((flow) => {
        flow.dashOffset -= dt * 46;
      });
      flashes = flashes.filter((flash) => {
        flash.t += dt;
        return flash.t < 0.7;
      });
      bubbles = bubbles.filter((bubble) => {
        if (bubble.delay > 0) {
          bubble.delay -= dt;
          return true;
        }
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
      drawFlows("trail");
      // Live flows sit above edges but below nodes: a long-range flow passes
      // behind foreign companies instead of appearing to run them over. The
      // hit itself is told by the target's flash ring and lit endpoints.
      drawFlows("live");
      drawNodes();
      drawFlashes();
      drawBubbles();
      drawFlowTooltip();
      ctx.restore();
      drawRoundBanner(rect);
    }

    // Hovering a gray lane's clipped gist opens the full sentence.
    function drawFlowTooltip() {
      if (!hoveredFlowKey) return;
      const box = flowLabelBoxes.find((item) => item.key === hoveredFlowKey);
      if (!box || !box.full) return;
      const width = 300;
      const lines = wrapText(box.full, width - 24);
      const height = lines.length * 17 + 22;
      const x = box.x + box.width / 2 - width / 2;
      const y = box.y - height - 8;
      ctx.save();
      ctx.fillStyle = "rgba(5,8,13,0.97)";
      ctx.strokeStyle = "rgba(148,163,184,0.8)";
      ctx.lineWidth = 1.2;
      roundedRect(ctx, x, y, width, height, 10);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = "#e5edf7";
      ctx.font = "11.5px 'Pretendard Variable', 'Segoe UI', Arial";
      ctx.textAlign = "left";
      lines.forEach((line, index) => ctx.fillText(line, x + 12, y + 18 + index * 17));
      ctx.restore();
    }

    function drawRoundBanner(rect) {
      if (!data || currentRoundIndex < 0 || !data.rounds[currentRoundIndex]) return;
      const round = data.rounds[currentRoundIndex];
      const title = String(round.title || "").slice(0, 60);
      ctx.save();
      ctx.fillStyle = "rgba(5,8,13,0.85)";
      ctx.fillRect(0, 0, rect.width, 44);
      // The round number is the anchor: a bright pill no one can miss.
      ctx.fillStyle = "rgba(56,189,248,0.16)";
      roundedRect(ctx, 12, 9, 116, 26, 13);
      ctx.fill();
      ctx.fillStyle = "#7dd3fc";
      ctx.font = "bold 15px 'Pretendard Variable', 'Segoe UI', Arial";
      ctx.textAlign = "left";
      const interactive = data.rounds.length && data.rounds[0].number === 0
        ? data.rounds.length - 1
        : data.rounds.length;
      const pillLabel = round.number === 0 ? "초기 충격" : `라운드 ${round.number} / ${interactive}`;
      ctx.fillText(pillLabel, 22, 28);
      ctx.fillStyle = "rgba(229,237,247,0.85)";
      ctx.font = "13px 'Pretendard Variable', 'Segoe UI', Arial";
      ctx.fillText(title, 142, 28);
      // Beat progress dots along the banner's right edge.
      const beatNow = currentBeatIndex();
      beats.forEach((beat, index) => {
        ctx.fillStyle = index < beatsActivated
          ? (index === beatNow ? "#67e8f9" : "rgba(229,237,247,0.55)")
          : "rgba(229,237,247,0.18)";
        ctx.beginPath();
        ctx.arc(rect.width - 16 - (beats.length - 1 - index) * 14, 22, 3.4, 0, Math.PI * 2);
        ctx.fill();
      });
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
      // light-green landmasses (fill when the landmass faces the viewer)
      WORLD_LAND.forEach((polygon) => {
        const points = polygon.map(([lon, lat]) => globeProject(lat, lon));
        const frontShare = points.filter((point) => point.depth > 0).length / points.length;
        if (frontShare > 0.55) {
          ctx.fillStyle = LAND_FILL;
          ctx.globalAlpha = Math.min(1, (frontShare - 0.55) / 0.35);
          ctx.beginPath();
          points.forEach((point, index) => (index ? ctx.lineTo(point.x, point.y) : ctx.moveTo(point.x, point.y)));
          ctx.closePath();
          ctx.fill();
          ctx.globalAlpha = 1;
        }
        strokeGeoPolyline(points, LAND_STROKE, "rgba(134,239,172,0.05)", 1.2);
      });
      ctx.fillStyle = "rgba(229,237,247,0.35)";
      ctx.font = "bold 12px Consolas, monospace";
      ctx.textAlign = "left";
      ctx.fillText("3D 지구 — 지구 위 드래그: 회전 · 바깥 드래그(또는 Shift): 화면 이동", -GLOBE_RADIUS - 60, -GLOBE_RADIUS - 40);
      ctx.restore();
    }

    const STAGE_LANE_LABELS = {
      upstream: "업스트림 (소재·장비·IP)",
      resource: "핵심 자원·캐파 (병목)",
      core: "코어 (생산·플랫폼)",
      downstream: "다운스트림 (유통·후공정)",
      market: "최종 수요 시장",
      external: "규제·외부 변수",
      other: "기타",
    };
    const STAGE_LANE_ORDER = ["upstream", "core", "downstream", "market", "external", "resource", "other"];
    // Muted identity hue per lane — enough to tell the zones apart at a
    // glance without competing with the data colors (outlook red/blue and
    // flow lanes stay the loudest things on stage).
    const STAGE_LANE_COLORS = {
      upstream: "#f59e0b",
      core: "#22d3ee",
      downstream: "#a78bfa",
      market: "#34d399",
      external: "#94a3b8",
      resource: "#fb7185",
      other: "#94a3b8",
    };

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
        const laneColor = STAGE_LANE_COLORS[stage] || STAGE_LANE_COLORS.other;
        ctx.save();
        roundedRect(ctx, x, y, width, height, 18);
        ctx.globalAlpha = 0.05;
        ctx.fillStyle = laneColor;
        ctx.fill();
        ctx.globalAlpha = 0.26;
        ctx.strokeStyle = laneColor;
        ctx.lineWidth = 1.4;
        ctx.stroke();
        ctx.globalAlpha = 1;
        // Screen-constant label: at whole-board zoom a world-space 12px label
        // shrinks below legibility, which is why the zones "disappeared".
        const labelScale = 1 / Math.max(0.45, Math.min(1, camera.zoom));
        const size = 12.5 * labelScale;
        const baseline = y + 10 + size;
        ctx.fillStyle = laneColor;
        roundedRect(ctx, x + 14, baseline - size * 0.78, 4 * labelScale, size * 0.95, 2 * labelScale);
        ctx.fill();
        ctx.font = `bold ${size}px Pretendard, 'Malgun Gothic', sans-serif`;
        ctx.textAlign = "left";
        haloText(STAGE_LANE_LABELS[stage] || stage.toUpperCase(), x + 14 + 9 * labelScale, baseline);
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
        ctx.font = "bold 11px Pretendard, 'Malgun Gothic', sans-serif";
        ctx.textAlign = "center";
        ctx.fillText("가치사슬 흐름", (x1 + x2) / 2, y - 10);
        ctx.restore();
      }
    }

    // Stylized equirectangular world for the geography mode: graticule plus soft
    // continent blobs (deliberately low-fi; nodes carry the real information).
    // World coastlines as (lon, lat) polygons — hand-simplified but recognizable,
    // with a real Korean peninsula, Japanese archipelago, and Taiwan.
    const WORLD_LAND = [
      // Eurasia (Iberia -> Scandinavia -> Siberia -> KOREA -> China -> SE Asia -> India -> Arabia -> Med)
      [[-9.5, 37], [-8.8, 40], [-9.3, 43], [-2, 43.5], [-4.8, 48.4], [-1.8, 49.7], [2.5, 51.1],
       [4.5, 53], [8, 55], [8, 56.8], [10.8, 59], [5, 61.5], [11, 65], [17, 69], [25, 71],
       [31, 70], [40, 66], [45, 68], [60, 69], [75, 73], [90, 75.5], [105, 77], [120, 73.5],
       [140, 72], [160, 69.8], [170, 66], [180, 65], [178, 64], [170, 60], [162, 56], [156, 51],
       [143, 53], [135, 44.8], [130.7, 42.3],
       [129.7, 40.8], [129.4, 37.5], [129.2, 35.2], [126.3, 34.5], [126.6, 36.9], [125.4, 38.6], [124.4, 40],
       [121.5, 40.9], [117.8, 38.5], [119.5, 35], [120.9, 32], [121.9, 30.9], [120, 26.8],
       [116.5, 23.3], [113.8, 22.2], [110, 20.3], [105.9, 18.8], [108.9, 15], [106.8, 10.5],
       [104.8, 8.5], [103.5, 1.3], [101, 3], [100.4, 7.2], [98.5, 10], [97.5, 16], [94.5, 16],
       [90.5, 22.1], [87, 21.2], [84, 18.5], [80.3, 15.7], [79.9, 10], [77.5, 8.1], [74.5, 13],
       [72.7, 19.2], [70, 22.5], [66.5, 25.2], [61.5, 25], [56.5, 26.5], [50, 30], [48, 29.5],
       [50.5, 25.8], [56, 24.5], [58.5, 22.5], [57.8, 19], [52.8, 17], [48.8, 14], [43.5, 12.7],
       [42.5, 15], [41, 19.5], [38.5, 21.5], [35, 27.8], [34.9, 29.5], [35.9, 34], [36.2, 36.8],
       [32.8, 36.2], [30.5, 36.3], [27.5, 36.7], [26.3, 38.3], [26.5, 40.3], [28.9, 41.1],
       [41.5, 41.4], [38, 46.5], [31.5, 46.3], [28.5, 44], [26.5, 41.5], [24, 40.5], [22.5, 40],
       [23.5, 38], [21.5, 36.8], [19.5, 40.2], [19, 41.8], [15.8, 43.5], [13.5, 45.6],
       [12.3, 44.8], [13.8, 42.5], [15.9, 41.9], [18.4, 40.1], [16.8, 38.9], [15.7, 37.9],
       [14.9, 40.2], [12.5, 41.9], [10.5, 42.9], [8.7, 44.4], [6.5, 43.2], [4, 43.5],
       [3.2, 41.9], [0, 39.5], [-0.5, 38.4], [-2.1, 36.7], [-4.4, 36.7], [-5.4, 36], [-9.5, 37]],
      // Africa
      [[-5.9, 35.8], [-9.8, 31], [-17, 21], [-16.5, 12], [-12.3, 7.5], [-4, 5.2], [3, 6.3],
       [9.5, 4], [9.8, -2], [13.2, -12], [14.5, -22.9], [18.4, -34], [25.7, -33.9], [32.5, -28.5],
       [35.5, -23.8], [40.5, -15], [39.2, -6], [41, -1.5], [44, 1], [46.5, 4], [51.4, 11.8],
       [43.5, 11.7], [43, 15], [38.5, 18], [34, 27.5], [32.5, 31], [25, 32], [19, 30.3],
       [10, 33.8], [10, 37.3], [2, 36.8], [-5.9, 35.8]],
      // North & Central America
      [[-166, 68.5], [-161, 70.3], [-156, 71.2], [-141, 69.5], [-128, 70], [-115, 69], [-110, 68],
       [-95, 72], [-85, 70], [-82, 73], [-75, 68], [-70, 62], [-64, 60], [-60, 52], [-66, 49],
       [-70, 43.7], [-74, 40.6], [-75.5, 35.2], [-81, 31], [-80, 26], [-81.8, 24.5], [-83, 29.2],
       [-89, 29.2], [-94, 29.7], [-97.5, 26], [-97, 21.5], [-95, 18.7], [-91, 18.4], [-87.5, 21.5],
       [-88.3, 15.7], [-83.5, 10.9], [-79.5, 9], [-84.9, 10], [-92, 14.7], [-96.5, 15.7],
       [-105, 20], [-106, 23.5], [-110, 23], [-113, 27], [-114.5, 31], [-117, 32.5], [-122, 37],
       [-124.5, 42.8], [-124, 48.4], [-128, 51], [-134, 57], [-140, 59.5], [-150, 59],
       [-152, 57.5], [-158, 56], [-165, 54.5], [-162, 58.5], [-166, 62], [-166, 68.5]],
      // South America
      [[-77.3, 8.7], [-75.5, 10.6], [-71.5, 12.4], [-64, 10.6], [-60, 8.5], [-52, 5.2], [-50, 0],
       [-44.5, -2.8], [-38.5, -4], [-34.8, -7], [-39, -13.5], [-40, -20], [-48, -25.5],
       [-53.5, -33.7], [-58.4, -34.6], [-62, -39], [-65.5, -45], [-68.3, -50], [-68.6, -52.6],
       [-71, -53.8], [-73.5, -50], [-73.7, -45], [-73, -41], [-71.5, -33], [-70.5, -25],
       [-71.5, -17.5], [-75.5, -14], [-81.3, -6], [-80.9, -1], [-79, 1], [-77.3, 8.7]],
      // Australia
      [[113.7, -22.2], [114, -26], [115.7, -33.5], [119, -34.5], [124, -33], [129, -31.7],
       [132, -32], [135.5, -34.8], [138.5, -35.5], [140, -38], [144, -38.5], [147, -38],
       [150, -37], [153, -30], [153.5, -27], [151, -24], [149, -20], [146, -18], [143, -14],
       [142.5, -10.7], [141, -15], [139, -17], [135.5, -15], [132, -11.3], [130, -12.5],
       [126, -14], [122, -17], [119, -20], [113.7, -22.2]],
      // New Zealand
      [[172.7, -34.4], [178, -37.5], [176, -41], [174, -41.2], [172.7, -34.4]],
      [[172.7, -40.5], [174, -41.5], [171, -44], [168, -46.5], [166.5, -45.8], [170, -43], [172.7, -40.5]],
      // Japan (Kyushu -> Honshu -> Hokkaido chain)
      [[130.4, 31.3], [129.5, 33.3], [131, 34.4], [132.5, 34.2], [135, 33.4], [136.9, 34.7],
       [138.9, 34.6], [140.9, 35.7], [141.5, 38.5], [141.9, 40.5], [140.3, 41.5], [141.5, 42.6],
       [144, 42.9], [145.8, 44.1], [142, 45.4], [140.3, 43.3], [139.8, 41.5], [139.9, 40],
       [138, 37.5], [136.7, 37.3], [135.9, 35.5], [133, 35.5], [130.9, 33.9], [129.6, 32.6],
       [130.4, 31.3]],
      // Taiwan
      [[121, 25.3], [121.9, 25], [121.2, 22.5], [120.2, 22.6], [120.1, 23.8], [121, 25.3]],
      // Britain & Ireland
      [[-5.7, 50], [-3, 50.7], [1.4, 51.3], [1.7, 52.7], [-0.2, 54.5], [-2.5, 56], [-3.3, 58.6],
       [-5, 58.6], [-6, 56], [-4.8, 54.5], [-3.1, 53.4], [-4.5, 52.5], [-5.3, 51.6], [-5.7, 50]],
      [[-6.2, 52], [-9.5, 51.5], [-10, 53.5], [-8, 55.3], [-6, 54.5], [-6.2, 52]],
      // Greenland
      [[-45, 59.8], [-53, 65], [-55, 69], [-54, 72.5], [-58, 76], [-50, 79], [-38, 80],
       [-25, 73.5], [-22, 70], [-32, 68], [-40, 64], [-43, 60], [-45, 59.8]],
      // Madagascar
      [[49.5, -12.2], [50.3, -15.5], [49.5, -19], [47, -24.5], [45, -25.5], [43.5, -21.5],
       [44, -17], [46.5, -14], [49.5, -12.2]],
      // Sumatra / Java / Borneo / Philippines / New Guinea
      [[95.3, 5.5], [98, 3.5], [102, 0], [105.5, -4], [106, -6], [104, -5.5], [100, -1],
       [96, 3], [95.3, 5.5]],
      [[105.5, -6.1], [110, -6.5], [114.5, -7.7], [114, -8.6], [108, -7.7], [105.5, -6.1]],
      [[109, 1.5], [113, 4.5], [117.5, 6.8], [119, 1], [116, -3.5], [113, -3.3], [110, -1], [109, 1.5]],
      [[120, 18.5], [122, 18.3], [124, 13], [126.5, 7.5], [125.5, 6], [122, 8], [121.5, 13],
       [119.8, 16.4], [120, 18.5]],
      [[131, -1], [136, -2], [141, -3], [146, -6.5], [150.5, -10.3], [147, -10], [142, -9],
       [138, -8], [134, -4], [131, -1]],
    ];
    const LAND_FILL = "rgba(134,239,172,0.16)";
    const LAND_STROKE = "rgba(134,239,172,0.4)";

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
      // light-green landmasses
      WORLD_LAND.forEach((polygon) => {
        ctx.fillStyle = LAND_FILL;
        ctx.strokeStyle = LAND_STROKE;
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        polygon.forEach(([lon, lat], index) => {
          const point = worldPointFromGeo(lat, lon);
          if (index) ctx.lineTo(point.x, point.y);
          else ctx.moveTo(point.x, point.y);
        });
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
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

    // Shared lane geometry. A perpendicular bow separates what would other-
    // wise be identical curves: opposite directions bow to opposite sides,
    // and extra parallel edges between the same pair bow further out — so
    // dashes and their labels can never stack on one path.
    function laneGeometry(from, to, extraLane) {
      const dx = to.x - from.x;
      const dy = to.y - from.y;
      const dist = Math.max(1, Math.hypot(dx, dy));
      // Bow to the LEFT of the travel direction: opposite directions then
      // land on opposite world sides with no extra bookkeeping.
      const bow = Math.min(22, dist * 0.05) + (extraLane || 0) * 26;
      const nx = (-dy / dist) * bow;
      const ny = (dx / dist) * bow;
      return {
        c1x: from.x + dx * 0.5 + nx, c1y: from.y + ny,
        c2x: from.x + dx * 0.5 + nx, c2y: to.y + ny,
        midX: (from.x + to.x) / 2 + nx * 0.75,
        midY: (from.y + to.y) / 2 + ny * 0.75,
      };
    }

    function drawEdges() {
      // While a flow animates over an edge, the base line steps back to a
      // faint ghost so the moving dash owns the color.
      const flowPairs = new Set();
      // Lanes carrying an ACTION flow tint their relationship label with the
      // lane colour, so the visible dash and its name agree. Message-only
      // lanes keep the neutral label — the cyan dots are not the lane's name.
      const actionLanes = new Set();
      flows.forEach((flow) => {
        flowPairs.add(`${flow.fromId}→${flow.toId}`);
        flowPairs.add(`${flow.toId}→${flow.fromId}`);
        if (!flow.isMessage) {
          actionLanes.add(`${flow.fromId}→${flow.toId}`);
          actionLanes.add(`${flow.toId}→${flow.fromId}`);
        }
      });
      // Selection-based muting waits until the round has finished playing.
      const selecting = !beatsPlaying() && Boolean(selectedNodeId && nodeById(selectedNodeId));
      // Stable per-pair lane index: the k-th edge between the same two nodes
      // bows further out than the first (data.edges order is stable).
      const pairSeen = new Map();
      data.edges.forEach((edge) => {
        const from = edgeEndpoint(edge, "from");
        const to = edgeEndpoint(edge, "to");
        if (!from || !to) return;
        if (!isNodeVisible(from) || !isNodeVisible(to)) return;
        if (viewMode === "globe" && ((from.depth ?? 1) <= 0 || (to.depth ?? 1) <= 0)) return;
        const hasFlow = flowPairs.has(`${edge.from}→${edge.to}`);
        const selTouch = selecting && (edge.from === selectedNodeId || edge.to === selectedNodeId);
        // While a node is selected, everything not touching it goes near-black.
        const mutedBySelection = selecting && !selTouch;
        const active = !hasFlow && (isActiveEdge(edge) || selTouch);
        // Zoomed out, context-to-context edges are noise: fade them until the
        // user leans in. Company and high-importance connections stay readable.
        const minorAtDistance = camera.zoom < 0.55 && !active && !hasFlow && !selTouch
          && from.type !== "company" && to.type !== "company"
          && from.importance !== "high" && to.importance !== "high";
        ctx.save();
        if (mutedBySelection) ctx.globalAlpha = 0.12;
        else if (minorAtDistance) ctx.globalAlpha = 0.25;
        ctx.strokeStyle = hasFlow
          ? "rgba(255,255,255,0.06)"
          : active ? edge.color : "rgba(255,255,255,0.13)";
        ctx.lineWidth = active ? edge.width + 1.3 : hasFlow ? Math.max(1, edge.width * 0.7) : edge.width;
        const pairKey = edge.from < edge.to ? `${edge.from}|${edge.to}` : `${edge.to}|${edge.from}`;
        const laneIndex = pairSeen.get(pairKey) || 0;
        pairSeen.set(pairKey, laneIndex + 1);
        const geom = laneGeometry(from, to, laneIndex);
        ctx.beginPath();
        ctx.moveTo(from.x, from.y);
        ctx.bezierCurveTo(geom.c1x, geom.c1y, geom.c2x, geom.c2y, to.x, to.y);
        ctx.stroke();
        if (!minorAtDistance) drawArrowHead(from, to, edge, active);
        if (!mutedBySelection && !minorAtDistance && (active || camera.zoom > 0.8)) {
          const laneAction = actionLanes.has(`${edge.from}→${edge.to}`);
          ctx.fillStyle = active || laneAction ? edge.color : "rgba(255,255,255,0.42)";
          ctx.font = "9px Consolas, monospace";
          ctx.textAlign = "center";
          haloText(edge.label, geom.midX, geom.midY - 8, 3);
        }
        ctx.restore();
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

    // Influence travels along the drawn relationship curve as an animated dash,
    // so causality reads on the edge itself. The current beat's flows are bright
    // and moving; past beats settle into a faint persistent tint so the round's
    // "who hit whom" stays reconstructable until the next round plays.
    // layer "trail": past beats, painted under the nodes as a faint record.
    // layer "live": the current beat, painted OVER the nodes — at whole-board
    // zoom the big circles would otherwise swallow most of the curve.
    function drawFlows(layer) {
      if (layer === "trail") flowLabelBoxes = []; // trail draws first each frame
      const beatNow = currentBeatIndex();
      // While beats play, flows follow the beat; selection muting comes after.
      const selecting = !beatsPlaying() && Boolean(selectedNodeId && nodeById(selectedNodeId));
      // Width and dash rhythm are screen-space: zooming out must not thin the
      // flow into invisibility.
      const zoomComp = Math.max(0.4, camera.zoom);
      flows.forEach((flow) => {
        const live = flow.beatIndex === beatNow;
        const involvesSelection = flow.fromId === selectedNodeId || flow.toId === selectedNodeId;
        // Selecting a company promotes its own flows to full strength — "what
        // did this actor exchange this round" is the point of clicking it.
        const emphasized = live || (selecting && involvesSelection);
        if (layer === "live" ? !emphasized : emphasized) return;
        const from = nodeById(flow.fromId);
        const to = nodeById(flow.toId);
        if (!from || !to) return;
        if (!isNodeVisible(from) || !isNodeVisible(to)) return;
        if (viewMode === "globe" && ((from.depth ?? 1) <= 0 || (to.depth ?? 1) <= 0)) return;
        ctx.save();
        // Flows unrelated to the selected node go near-black with the edges.
        // While beats play, trails recede hard — at whole-board zoom the
        // screen-space width compensation makes a 0.35-alpha trail look as
        // "on" as the live lane, which reads as a stuck highlight.
        ctx.globalAlpha = selecting && !involvesSelection
          ? 0.04
          : emphasized ? 0.95 : beatsPlaying() ? 0.14 : 0.35;
        ctx.strokeStyle = flow.color;
        ctx.lineWidth = (emphasized ? (flow.isMessage ? 2.4 : 3.6) : 1.6) / zoomComp;
        const dash = emphasized ? (flow.isMessage ? [5, 9] : [14, 10]) : [3, 7];
        ctx.setLineDash(dash.map((v) => v / zoomComp));
        ctx.lineDashOffset = flow.dashOffset / zoomComp;
        ctx.shadowColor = flow.color;
        ctx.shadowBlur = emphasized ? 12 : 0;
        // Same bowed path as the lane's first edge in this direction, so the
        // dash rides its own lane and opposite directions stay apart.
        const geom = laneGeometry(from, to, 0);
        ctx.beginPath();
        ctx.moveTo(from.x, from.y);
        ctx.bezierCurveTo(geom.c1x, geom.c1y, geom.c2x, geom.c2y, to.x, to.y);
        ctx.stroke();
        // No-edge (gray) lanes explain themselves: the action gist rides the
        // lane where a relationship label would otherwise sit.
        if (flow.label && (emphasized || camera.zoom > 0.8)) {
          ctx.shadowBlur = 0;
          ctx.setLineDash([]);
          ctx.fillStyle = "#cbd5e1";
          ctx.font = "10px Pretendard, 'Malgun Gothic', sans-serif";
          ctx.textAlign = "center";
          haloText(flow.label, geom.midX, geom.midY - 8, 3);
          const labelWidth = ctx.measureText(flow.label).width;
          flowLabelBoxes.push({
            key: `${flow.fromId}→${flow.toId}`,
            x: geom.midX - labelWidth / 2 - 8,
            y: geom.midY - 22,
            width: labelWidth + 16,
            height: 22,
            full: flow.full,
          });
        }
        ctx.restore();
      });
      ctx.setLineDash([]);
    }

    // A one-shot expanding ring marks the recipient the moment a move lands.
    function drawFlashes() {
      flashes.forEach((flash) => {
        const node = nodeById(flash.nodeId);
        if (!node || !isNodeVisible(node)) return;
        if (viewMode === "globe" && (node.depth ?? 1) <= 0) return;
        const progress = flash.t / 0.7;
        const radius = node.radius * nodeScale(node);
        ctx.save();
        ctx.globalAlpha = 0.8 * (1 - progress);
        ctx.strokeStyle = "#e5edf7";
        ctx.lineWidth = 2.4;
        ctx.beginPath();
        ctx.arc(node.x, node.y, radius + 6 + progress * 34, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
      });
    }

    // Company logos inside nodes: fetched once per company, drawn only after
    // load. No image (unknown company, offline, headless) means no change.
    const logoCache = new Map();

    function logoFor(name) {
      const key = String(name || "").toLowerCase().trim();
      const cached = logoCache.get(key);
      if (cached) return cached.ready ? cached.img : null;
      const entry = {img: null, ready: false};
      logoCache.set(key, entry);
      const resolve = typeof window !== "undefined" ? window.EpersonaResolveCompanyDomain : null;
      const domain = resolve ? resolve(name) : null;
      if (!domain || typeof Image === "undefined") return null;
      const img = new Image();
      img.onload = () => {
        entry.img = img;
        entry.ready = true;
      };
      img.src = `https://www.google.com/s2/favicons?domain=${domain}&sz=64`;
      return null;
    }

    // Screen scale of a node in the current view mode: geographic modes shrink
    // circles (dense metros further, via adapter geoScale) and the globe adds
    // perspective depth.
    function nodeScale(node) {
      const depthScale = viewMode === "globe" && node.depth !== undefined
        ? 0.72 + 0.28 * ((node.depth + 1) / 2)
        : 1;
      const modeScale = viewMode === "chain" ? 1 : 0.58 * (node.geoScale || 1);
      return depthScale * modeScale;
    }

    function drawNodes() {
      let nodes = visibleNodes();
      if (viewMode === "globe") {
        nodes = [...nodes].sort((a, b) => (a.depth ?? 1) - (b.depth ?? 1));
      }
      const labelJobs = [];
      // During playback the beat owns the stage; a selection takes over only
      // once the round has finished playing.
      const spot = beatsPlaying()
        ? spotlightSet()
        : selectedNodeId && nodeById(selectedNodeId)
          ? relatedSet(selectedNodeId)
          : null;
      nodes.forEach((node) => {
        const active = activeNodeIds.includes(node.id);
        const selected = selectedNodeId === node.id;
        const dimmed = Boolean(spot) && !spot.has(node.id) && !selected;
        const outlook = node.outlook;
        const backSide = viewMode === "globe" && (node.depth ?? 1) <= 0;
        // A touchable object reacts before it is clicked.
        const hovered = node.id === hoveredNodeId && !dragging;
        const scale = nodeScale(node) * (hovered ? 1.06 : 1);
        ctx.save();
        ctx.translate(node.x, node.y);
        ctx.scale(scale, scale);
        if (backSide) ctx.globalAlpha = 0.16;
        else if (dimmed) ctx.globalAlpha = 0.3;
        // Stage hierarchy: the beat's participants must outshine everything,
        // idle outlook rings sit a tier below, and dimmed nodes lose their
        // glow entirely — otherwise company rings blaze through every beat
        // while non-company targets (clusters, markets) never read as lit.
        const ringColor = outlook
          ? outlook.color
          : node.isBottleneck || active || selected ? node.color : "rgba(255,255,255,0.22)";
        ctx.shadowColor = ringColor;
        ctx.shadowBlur = dimmed
          ? 0
          : active ? 34 : outlook ? 18 : node.isBottleneck || selected ? 22 : 0;
        ctx.fillStyle = "rgba(12,17,27,0.96)";
        ctx.strokeStyle = ringColor;
        ctx.lineWidth = active ? 5.2 : outlook ? 4.5 : node.isBottleneck || selected ? 4 : 1.4;
        ctx.beginPath();
        ctx.arc(0, 0, node.radius, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.shadowBlur = 0;
        ctx.strokeStyle = node.color;
        ctx.globalAlpha = backSide ? 0.16 : dimmed ? 0.24 : 0.5;
        ctx.beginPath();
        ctx.arc(0, 0, node.radius - 8, 0, Math.PI * 2);
        ctx.stroke();
        ctx.globalAlpha = backSide ? 0.16 : dimmed ? 0.4 : 1;
        if (node.type === "company") {
          const logo = logoFor(node.name);
          if (logo) {
            const logoRadius = 12;
            const logoY = -node.radius * 0.45;
            ctx.save();
            ctx.beginPath();
            ctx.arc(0, logoY, logoRadius, 0, Math.PI * 2);
            ctx.fillStyle = "#fff";
            ctx.fill();
            ctx.clip();
            ctx.drawImage(logo, -logoRadius + 2, logoY - logoRadius + 2, logoRadius * 2 - 4, logoRadius * 2 - 4);
            ctx.restore();
          }
        }
        if (outlook) {
          // The outlook arrow is a key signal and tiny, so it always draws.
          ctx.textAlign = "center";
          ctx.fillStyle = outlook.color;
          ctx.font = "bold 13px 'Pretendard Variable', 'Segoe UI', Arial";
          haloText(outlook.arrow, 0, node.isBottleneck ? node.radius + 22 : -node.radius - 12);
        }
        ctx.restore();
        if (!backSide) labelJobs.push({node, scale, active, selected, dimmed});
      });
      drawNodeLabels(labelJobs);
    }

    // Label LOD + de-overlap: labels draw in priority order and any label that
    // would overlap an already-drawn one is skipped, except for nodes the user
    // is interacting with. Zoomed-out views drop minor labels first.
    function labelPriority(job) {
      return (job.selected ? 8 : 0) + (job.active ? 6 : 0) + (job.node.isBottleneck ? 3 : 0)
        + (job.node.importance === "high" ? 2 : job.node.importance === "medium" ? 1 : 0)
        + (job.node.type === "company" ? 1 : 0);
    }

    function drawNodeLabels(jobs) {
      const placed = [];
      jobs.sort((a, b) => labelPriority(b) - labelPriority(a));
      jobs.forEach((job) => {
        const {node, scale, active, selected} = job;
        const mustShow = active || selected;
        const screenRadius = node.radius * scale * camera.zoom;
        if (!mustShow && screenRadius < 24 && labelPriority(job) < 3) return;
        ctx.font = "bold 13px 'Pretendard Variable', 'Segoe UI', Arial";
        const width = Math.max(ctx.measureText(node.name).width + 18, 64) * scale;
        const height = 46 * scale;
        const rect = {x: node.x - width / 2, y: node.y - height / 2, w: width, h: height};
        const collides = placed.some((other) =>
          rect.x < other.x + other.w && other.x < rect.x + rect.w
          && rect.y < other.y + other.h && other.y < rect.y + rect.h);
        if (collides && !mustShow) return;
        placed.push(rect);
        ctx.save();
        // While something is spotlighted or selected, background labels recede
        // almost completely — the highlight should own the screen.
        if (job.dimmed) ctx.globalAlpha = 0.15;
        ctx.translate(node.x, node.y);
        ctx.scale(scale, scale);
        ctx.textAlign = "center";
        ctx.fillStyle = "#ffffff";
        ctx.font = "bold 13px 'Pretendard Variable', 'Segoe UI', Arial";
        haloText(node.name, 0, -2);
        if (!job.dimmed && (screenRadius >= 32 || mustShow)) {
          ctx.fillStyle = node.color;
          ctx.font = "bold 8px Consolas, monospace";
          haloText(node.role.toUpperCase(), 0, 16, 3);
          if (viewMode !== "chain" && node.hqCountry && (node.depth === undefined || node.depth > 0)) {
            ctx.fillStyle = "rgba(229,237,247,0.55)";
            ctx.font = "9px Consolas, monospace";
            haloText(node.hqCountry.toUpperCase(), 0, node.radius + 14, 3);
          }
        }
        if (node.isBottleneck) {
          ctx.fillStyle = "#fca5a5";
          ctx.font = "bold 9px Consolas, monospace";
          haloText("병목", 0, -node.radius - 12, 3);
        }
        ctx.restore();
      });
    }

    function drawBubbles() {
      bubbles.forEach((bubble) => {
        if (bubble.delay > 0) return;
        // Re-anchor every frame so the bubble rides its node through map/globe
        // layout changes and globe rotation.
        const node = nodeById(bubble.nodeId);
        if (!node || !isNodeVisible(node)) return;
        if (viewMode === "globe" && (node.depth ?? 1) <= 0) return;
        const width = 250;
        const lines = wrapText(bubble.text, width - 24);
        const height = lines.length * 17 + 24;
        const x = node.x - width / 2;
        const y = node.y - node.radius * nodeScale(node) - 24 - height;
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
        ctx.font = "11.5px 'Pretendard Variable', 'Segoe UI', Arial";
        ctx.textAlign = "left";
        lines.forEach((line, index) => ctx.fillText(line, x + 12, y + 20 + index * 17));
        ctx.restore();
      });
    }

    function wrapText(text, maxWidth) {
      const words = String(text || "").split(/\s+/);
      const lines = [];
      let line = "";
      ctx.font = "11.5px 'Pretendard Variable', 'Segoe UI', Arial";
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

    // Text on a busy canvas: a dark halo keeps labels readable over edges.
    function haloText(text, x, y, haloWidth) {
      ctx.save();
      ctx.lineJoin = "round";
      ctx.lineWidth = haloWidth || 4;
      ctx.strokeStyle = "rgba(5, 8, 13, 0.88)";
      ctx.strokeText(text, x, y);
      ctx.restore();
      ctx.fillText(text, x, y);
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
      dragMoved = false;
      // On the globe: grabbing the sphere spins it, grabbing empty space (or
      // holding Shift) pans the view like every other mode.
      let rotating = false;
      if (viewMode === "globe" && !event.shiftKey) {
        const point = worldPoint(event.clientX, event.clientY);
        rotating = Math.sqrt(point.x * point.x + point.y * point.y) <= GLOBE_RADIUS;
      }
      dragStart = {
        x: event.clientX,
        y: event.clientY,
        cameraX: camera.targetX,
        cameraY: camera.targetY,
        theta: globeTheta,
        rotating,
      };
    });

    window.addEventListener("mouseup", () => {
      dragging = false;
      // A drag ends with a click event; ignore it so panning never clears the
      // current selection. Reset on the next mousedown.
      window.setTimeout(() => { dragMoved = false; }, 0);
    });

    window.addEventListener("mousemove", (event) => {
      if (!dragging) return;
      if (Math.abs(event.clientX - dragStart.x) + Math.abs(event.clientY - dragStart.y) > 4) {
        dragMoved = true;
      }
      if (dragStart.rotating) {
        globeTheta = dragStart.theta + (event.clientX - dragStart.x) * 0.006 / camera.zoom;
        globeSpinPauseUntil = performance.now() + 2600;
        camera.targetY = dragStart.cameraY + event.clientY - dragStart.y;
        updateGlobePositions();
        return;
      }
      camera.targetX = dragStart.cameraX + event.clientX - dragStart.x;
      camera.targetY = dragStart.cameraY + event.clientY - dragStart.y;
    });

    function nodeAtPoint(clientX, clientY) {
      if (!data) return null;
      const point = worldPoint(clientX, clientY);
      return [...visibleNodes()]
        .filter((node) => viewMode !== "globe" || (node.depth ?? 1) > 0)
        .reverse()
        .find((node) => {
          const dx = point.x - node.x;
          const dy = point.y - node.y;
          return Math.sqrt(dx * dx + dy * dy) <= node.radius * nodeScale(node);
        }) || null;
    }

    function selectNodeAt(clientX, clientY) {
      const hit = nodeAtPoint(clientX, clientY);
      selectedNodeId = hit ? hit.id : "";
      renderNodeDetail();
      renderScenarioDetail(); // keep the scenario panel's highlight in sync
      if (hit) {
        // Keep the panel the user deliberately chose. The active panel moves
        // to this actor's row instead of every canvas tap forcing 노드.
        scrollActivePanelToNode(hit);
      }
    }

    canvas.addEventListener("mousemove", (event) => {
      if (dragging) return;
      const hit = nodeAtPoint(event.clientX, event.clientY);
      hoveredNodeId = hit ? hit.id : "";
      // Node hover wins; otherwise check the gray-lane gist labels.
      let flowHit = null;
      if (!hit && flowLabelBoxes.length) {
        const point = worldPoint(event.clientX, event.clientY);
        flowHit = flowLabelBoxes.find((box) =>
          point.x >= box.x && point.x <= box.x + box.width
          && point.y >= box.y && point.y <= box.y + box.height) || null;
      }
      hoveredFlowKey = flowHit ? flowHit.key : "";
      canvas.style.cursor = hit || flowHit ? "pointer" : "grab";
    });

    canvas.addEventListener("mouseleave", () => {
      hoveredNodeId = "";
      hoveredFlowKey = "";
      canvas.style.cursor = "grab";
    });

    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      const before = worldPoint(event.clientX, event.clientY);
      const factor = event.deltaY < 0 ? 1.12 : 0.89;
      camera.targetZoom = Math.max(minimumZoom(), Math.min(maximumZoom(), camera.targetZoom * factor));
      const rect = canvas.getBoundingClientRect();
      camera.targetX = event.clientX - rect.left - before.x * camera.targetZoom;
      camera.targetY = event.clientY - rect.top - before.y * camera.targetZoom;
    }, {passive: false});

    // ---- Touch: parallel to the mouse handlers above, not a replacement —
    // desktop drag/wheel is untouched. One finger mirrors mouse drag (pan or
    // globe-spin); two fingers pinch-zoom around their midpoint. A tap is
    // selected directly on touchend because preventDefault on touchstart can
    // suppress the browser's compatibility click on some mobile engines.
    let pinchStart = null;
    let touchGestureWasPinch = false;

    function touchDistance(touches) {
      return Math.hypot(touches[0].clientX - touches[1].clientX, touches[0].clientY - touches[1].clientY);
    }
    function touchMidpoint(touches) {
      return {x: (touches[0].clientX + touches[1].clientX) / 2, y: (touches[0].clientY + touches[1].clientY) / 2};
    }

    canvas.addEventListener("touchstart", (event) => {
      if (event.touches.length >= 2) {
        dragging = false;
        touchGestureWasPinch = true;
        const mid = touchMidpoint(event.touches);
        const rect = canvas.getBoundingClientRect();
        pinchStart = {
          distance: touchDistance(event.touches),
          zoom: camera.targetZoom,
          worldX: (mid.x - rect.left - camera.targetX) / camera.targetZoom,
          worldY: (mid.y - rect.top - camera.targetY) / camera.targetZoom,
        };
        event.preventDefault();
        return;
      }
      pinchStart = null;
      touchGestureWasPinch = false;
      const touch = event.touches[0];
      if (!touch) return;
      dragging = true;
      dragMoved = false;
      let rotating = false;
      if (viewMode === "globe") {
        const point = worldPoint(touch.clientX, touch.clientY);
        rotating = Math.sqrt(point.x * point.x + point.y * point.y) <= GLOBE_RADIUS;
      }
      dragStart = {
        x: touch.clientX, y: touch.clientY,
        cameraX: camera.targetX, cameraY: camera.targetY,
        theta: globeTheta, rotating,
      };
      event.preventDefault();
    }, {passive: false});

    canvas.addEventListener("touchmove", (event) => {
      if (event.touches.length >= 2 && pinchStart) {
        const distance = touchDistance(event.touches);
        const mid = touchMidpoint(event.touches);
        const factor = distance / Math.max(1, pinchStart.distance);
        camera.targetZoom = Math.max(minimumZoom(), Math.min(maximumZoom(), pinchStart.zoom * factor));
        const rect = canvas.getBoundingClientRect();
        camera.targetX = mid.x - rect.left - pinchStart.worldX * camera.targetZoom;
        camera.targetY = mid.y - rect.top - pinchStart.worldY * camera.targetZoom;
        event.preventDefault();
        return;
      }
      if (!dragging || !event.touches.length) return;
      const touch = event.touches[0];
      if (Math.abs(touch.clientX - dragStart.x) + Math.abs(touch.clientY - dragStart.y) > 4) {
        dragMoved = true;
      }
      if (dragStart.rotating) {
        globeTheta = dragStart.theta + (touch.clientX - dragStart.x) * 0.006 / camera.zoom;
        globeSpinPauseUntil = performance.now() + 2600;
        camera.targetY = dragStart.cameraY + touch.clientY - dragStart.y;
        updateGlobePositions();
        event.preventDefault();
        return;
      }
      camera.targetX = dragStart.cameraX + touch.clientX - dragStart.x;
      camera.targetY = dragStart.cameraY + touch.clientY - dragStart.y;
      event.preventDefault();
    }, {passive: false});

    canvas.addEventListener("touchend", (event) => {
      if (event.touches.length < 2) pinchStart = null;
      if (event.touches.length === 0) {
        const touch = event.changedTouches && event.changedTouches[0];
        const shouldSelect = !touchGestureWasPinch && !dragMoved && touch;
        dragging = false;
        if (shouldSelect) selectNodeAt(touch.clientX, touch.clientY);
        touchGestureWasPinch = false;
        window.setTimeout(() => { dragMoved = false; }, 0);
      }
    });

    canvas.addEventListener("touchcancel", () => {
      dragging = false;
      dragMoved = false;
      pinchStart = null;
      touchGestureWasPinch = false;
    });

    canvas.addEventListener("click", (event) => {
      if (!data || dragging || dragMoved) return;
      // Same scaled hit-test as hover, so what highlights is what selects.
      selectNodeAt(event.clientX, event.clientY);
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
        applyViewMode(viewMode === "chain" ? "map" : viewMode === "map" ? "globe" : "chain");
        return viewMode;
      },
      setViewMode: (mode) => {
        applyViewMode(mode);
        return viewMode;
      },
      // Intro/showcase entry point: globe view with round playback already running.
      startCinematic: () => {
        applyViewMode("globe");
        startAutoPlay();
      },
      // 전체화면 entry point. Deliberately NOT startCinematic: going fullscreen
      // must not throw the user into a different view mode, and must not arm
      // the autoplay chain — that chain keeps re-scheduling itself, so rounds
      // would start advancing on their own minutes later while the user is
      // reading a node. Replays the round already on screen (or the first one
      // if nothing has played yet) and then stops; 자동 재생 stays a button.
      // Read-only view state, used by the Q&A panel to resolve "this company".
      selectedNodeName: () => {
        const node = nodeById(selectedNodeId);
        return node ? node.name : "";
      },
      currentRoundNumber: () => {
        if (!data || currentRoundIndex < 0) return null;
        const round = data.rounds[currentRoundIndex];
        return round ? round.number : null;
      },
      nextRound: () => playRound(),
      showRoundComplete,
      skipBeats,
      toggleAutoPlay,
      pauseAutoPlay: stopAutoPlay,
      resetPlayback: () => {
        stopAutoPlay();
        activeNodeIds = [];
        activeEdgeKeys = [];
        globeThetaTarget = null;
        bubbles = [];
        flows = [];
        flashes = [];
        beats = [];
        roundClock = 0;
        beatsActivated = 0;
        currentRoundIndex = -1;
        renderRoundLog();
        if (onRoundChange) onRoundChange(-1, data ? data.rounds.length : 0);
        fitView();
      },
    };
  }

  window.EpersonaValueChainCanvas = {
    create: createValueChainCanvas,
  };
})();
