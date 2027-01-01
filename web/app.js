/* Shabd-Soch — Interactive Crossword Game, AI Persona Replay & Learning Visualizer */

const PERSONA_META = {
  sports_fan: { label: "Sports Fan", limit: 3, color: "#d95d39" },
  entertainment_fan: { label: "Entertainment Fan", limit: 4, color: "#3b82f6" },
  current_affairs_fan: { label: "Current Affairs Fan", limit: 6, color: "#8b5cf6" },
};

const state = {
  manifest: null,
  activeTab: "play",
  currentMeta: null,
  currentPuzzle: null, // normalized shape
  // Play state
  userGrid: [],
  cellFlags: [], // "", "correct", "wrong"
  selectedCell: null, // {r, c}
  direction: "across",
  timerSeconds: 0,
  timerHandle: null,
  solvedShown: false,
  // Replay state
  activePersona: "sports_fan",
  replayStep: 0,
  replayTimer: null,
  // Learning data
  improvementLog: null,
  ablation: null,
};

const $ = (id) => document.getElementById(id);

/* ---------------- Initialization ---------------- */

async function init() {
  initTheme();
  wireTabs();
  wireToolbar();

  const res = await fetch("data/manifest.json");
  state.manifest = await res.json();

  if (state.manifest.has_log) {
    state.improvementLog = await (await fetch("data/improvement_log.json")).json();
  }
  if (state.manifest.has_ablation) {
    state.ablation = await (await fetch("data/ablation.json")).json();
  }

  renderPuzzleChips();
  renderLearningTab();

  if (state.manifest.puzzles.length > 0) {
    await loadPuzzle(state.manifest.puzzles[0]);
  }
}

function initTheme() {
  const saved = localStorage.getItem("shabd_soch_theme");
  if (saved) document.documentElement.setAttribute("data-theme", saved);
  $("themeToggle").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("shabd_soch_theme", next);
  });
}

function wireTabs() {
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
}

function switchTab(tab) {
  state.activeTab = tab;
  document.querySelectorAll(".nav-tab").forEach((b) => {
    const on = b.dataset.tab === tab;
    b.classList.toggle("active", on);
    b.setAttribute("aria-selected", on ? "true" : "false");
  });
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
  $(`tab-${tab}`).classList.add("active");
  $("pickerBar").classList.toggle("hidden", tab === "learn");
  $("timerPill").classList.toggle("hidden", tab !== "play");
  $("solvedPill").classList.toggle("hidden", tab !== "play");
  if (tab !== "replay") stopReplayTimer();
}

function wireToolbar() {
  $("btnCheckWord").addEventListener("click", checkActiveWord);
  $("btnRevealLetter").addEventListener("click", revealSelectedLetter);
  $("btnCheckAll").addEventListener("click", checkAllWords);
  $("btnReset").addEventListener("click", resetPlayState);

  $("btnReplayPlay").addEventListener("click", toggleReplayPlay);
  $("btnReplayStep").addEventListener("click", () => {
    stopReplayTimer();
    stepReplay();
  });
  $("btnReplayReset").addEventListener("click", () => {
    stopReplayTimer();
    state.replayStep = 0;
    renderReplayView();
  });

  $("btnModalClose").addEventListener("click", () => $("winModal").classList.add("hidden"));
  $("btnModalReplay").addEventListener("click", () => {
    $("winModal").classList.add("hidden");
    switchTab("replay");
  });
  $("winModal").addEventListener("click", (e) => {
    if (e.target === $("winModal")) $("winModal").classList.add("hidden");
  });

  window.addEventListener("keydown", handleGlobalKeydown);
}

/* ---------------- Puzzle Loading & Normalization ---------------- */

function normalizePuzzle(raw, meta) {
  if (meta.kind === "news") {
    return {
      kind: "news",
      id: raw.puzzle_id,
      date: raw.news_date,
      size: raw.grid.length,
      grid: raw.grid,
      words: raw.words.map((w) => ({
        id: w.id,
        number: parseInt(w.id, 10),
        direction: w.direction,
        row: w.row - 1,
        col: w.col - 1,
        answer: w.answer.toUpperCase(),
        clue: w.clue,
        topic: w.topic,
        source: w.source,
      })),
      plays: raw.plays || [],
    };
  }
  // Classic APIverve puzzle
  return {
    kind: "classic",
    id: meta.id,
    date: `${raw.theme} · ${raw.difficulty}`,
    size: raw.grid.length,
    grid: raw.grid,
    words: raw.clues
      .filter((c) => c.row > 0 && c.col > 0)
      .map((c) => ({
        id: `${c.number}${c.direction === "across" ? "A" : "D"}`,
        number: c.number,
        direction: c.direction,
        row: c.row - 1,
        col: c.col - 1,
        answer: c.answer.toUpperCase(),
        clue: c.clue,
        topic: raw.theme,
        source: null,
      })),
    plays: [],
  };
}

function renderPuzzleChips() {
  const wrap = $("puzzleChips");
  wrap.innerHTML = "";
  for (const meta of state.manifest.puzzles) {
    const btn = document.createElement("button");
    btn.className = "chip";
    btn.dataset.id = meta.id;
    btn.innerHTML = `<span class="chip-title">${meta.title}</span><span class="chip-sub">${meta.subtitle}</span>`;
    btn.addEventListener("click", () => loadPuzzle(meta));
    wrap.appendChild(btn);
  }
}

async function loadPuzzle(meta) {
  stopReplayTimer();
  const raw = await (await fetch(meta.file)).json();
  state.currentMeta = meta;
  state.currentPuzzle = normalizePuzzle(raw, meta);

  document.querySelectorAll(".chip").forEach((c) => {
    c.classList.toggle("active", c.dataset.id === meta.id);
  });

  $("puzzleBadge").textContent =
    meta.kind === "news" ? `${meta.subtitle} · 9×9 News` : `${meta.subtitle} · APIverve`;

  resetPlayState();
  state.activePersona = "sports_fan";
  state.replayStep = 0;
  renderReplayView();
}

function resetPlayState() {
  const p = state.currentPuzzle;
  if (!p) return;
  state.userGrid = p.grid.map((row) =>
    row.split("").map((ch) => (ch === "#" ? "#" : ""))
  );
  state.cellFlags = p.grid.map((row) => row.split("").map(() => ""));
  state.solvedShown = false;

  const firstWord = p.words[0];
  state.selectedCell = firstWord ? { r: firstWord.row, c: firstWord.col } : null;
  state.direction = firstWord ? firstWord.direction : "across";

  $("sourceCard").classList.add("hidden");
  startTimer();
  renderPlayView();
}

function startTimer() {
  if (state.timerHandle) clearInterval(state.timerHandle);
  state.timerSeconds = 0;
  updateTimerLabel();
  state.timerHandle = setInterval(() => {
    if (state.activeTab === "play" && !state.solvedShown) {
      state.timerSeconds++;
      updateTimerLabel();
    }
  }, 1000);
}

function updateTimerLabel() {
  const m = String(Math.floor(state.timerSeconds / 60)).padStart(2, "0");
  const s = String(state.timerSeconds % 60).padStart(2, "0");
  $("timerPill").textContent = `${m}:${s}`;
}

/* ---------------- Word Helpers ---------------- */

function wordCells(word) {
  const dr = word.direction === "across" ? 0 : 1;
  const dc = word.direction === "across" ? 1 : 0;
  return Array.from({ length: word.answer.length }, (_, i) => ({
    r: word.row + i * dr,
    c: word.col + i * dc,
  }));
}

function findWordAt(r, c, prefDir) {
  const p = state.currentPuzzle;
  if (!p) return null;
  const matches = p.words.filter((w) =>
    wordCells(w).some((cell) => cell.r === r && cell.c === c)
  );
  if (!matches.length) return null;
  return matches.find((w) => w.direction === prefDir) || matches[0];
}

function isWordSolved(word) {
  return wordCells(word).every(
    ({ r, c }, i) => state.userGrid[r][c] === word.answer[i]
  );
}

function buildNumberMap(puzzle) {
  const map = new Map();
  for (const w of puzzle.words) {
    map.set(`${w.row},${w.col}`, w.number);
  }
  return map;
}

/* ---------------- Render Play View ---------------- */

function renderPlayView() {
  const p = state.currentPuzzle;
  if (!p) return;
  const activeWord = state.selectedCell
    ? findWordAt(state.selectedCell.r, state.selectedCell.c, state.direction)
    : null;
  if (activeWord) state.direction = activeWord.direction;

  const activeSet = new Set(
    activeWord ? wordCells(activeWord).map(({ r, c }) => `${r},${c}`) : []
  );

  // Active clue banner
  if (activeWord) {
    $("activeClueNum").textContent = activeWord.id;
    $("activeClueText").textContent = `${activeWord.clue} (${activeWord.answer.length})`;
  } else {
    $("activeClueNum").textContent = "—";
    $("activeClueText").textContent = "Select a cell or clue to begin.";
  }

  // Grid
  const gridEl = $("playGrid");
  gridEl.style.gridTemplateColumns = `repeat(${p.size}, 1fr)`;
  gridEl.innerHTML = "";
  const numMap = buildNumberMap(p);

  for (let r = 0; r < p.size; r++) {
    for (let c = 0; c < p.size; c++) {
      const div = document.createElement("div");
      const isBlock = p.grid[r][c] === "#";
      div.className = "cell" + (p.size >= 12 ? " grid-15" : "");
      if (isBlock) {
        div.classList.add("block");
        gridEl.appendChild(div);
        continue;
      }

      const key = `${r},${c}`;
      if (activeSet.has(key)) div.classList.add("in-word");
      if (state.selectedCell && state.selectedCell.r === r && state.selectedCell.c === c) {
        div.classList.add("selected");
      }
      if (state.cellFlags[r][c]) div.classList.add(state.cellFlags[r][c]);

      const num = numMap.get(key);
      if (num !== undefined) {
        const span = document.createElement("span");
        span.className = "cell-num";
        span.textContent = num;
        div.appendChild(span);
      }

      const letter = document.createElement("span");
      letter.className = "cell-letter";
      letter.textContent = state.userGrid[r][c];
      div.appendChild(letter);

      div.addEventListener("click", () => {
        if (state.selectedCell && state.selectedCell.r === r && state.selectedCell.c === c) {
          const altDir = state.direction === "across" ? "down" : "across";
          if (findWordAt(r, c, altDir)) state.direction = altDir;
        }
        state.selectedCell = { r, c };
        renderPlayView();
      });

      gridEl.appendChild(div);
    }
  }

  // Clues lists
  renderClueList("acrossList", p.words.filter((w) => w.direction === "across"), activeWord);
  renderClueList("downList", p.words.filter((w) => w.direction === "down"), activeWord);

  // Solved counter & source card
  const solvedCount = p.words.filter(isWordSolved).length;
  $("solvedPill").textContent = `${solvedCount} / ${p.words.length}`;

  if (activeWord && activeWord.source && isWordSolved(activeWord)) {
    $("sourceTopic").textContent = activeWord.topic.replace("_", " ");
    $("sourceDate").textContent = activeWord.source.published_date;
    $("sourceTitle").textContent = activeWord.source.title;
    $("sourceLink").href = activeWord.source.url;
    $("sourceCard").classList.remove("hidden");
  } else {
    $("sourceCard").classList.add("hidden");
  }

  if (solvedCount === p.words.length && p.words.length > 0 && !state.solvedShown) {
    state.solvedShown = true;
    showWinModal();
  }
}

function renderClueList(elId, words, activeWord) {
  const ul = $(elId);
  ul.innerHTML = "";
  for (const w of words.sort((a, b) => a.number - b.number)) {
    const li = document.createElement("li");
    li.className = "clue-item";
    if (activeWord && activeWord.id === w.id) li.classList.add("active");
    if (isWordSolved(w)) li.classList.add("solved");
    li.innerHTML = `<span class="clue-num">${w.id}</span><span>${w.clue}</span><span class="clue-len">${w.answer.length}</span>`;
    li.addEventListener("click", () => {
      state.selectedCell = { r: w.row, c: w.col };
      state.direction = w.direction;
      renderPlayView();
    });
    ul.appendChild(li);
  }
}

/* ---------------- Keyboard & Actions ---------------- */

function handleGlobalKeydown(e) {
  if (state.activeTab !== "play" || !state.currentPuzzle || !state.selectedCell) return;
  if (!$("winModal").classList.contains("hidden")) return;
  if (e.metaKey || e.ctrlKey || e.altKey) return;

  const p = state.currentPuzzle;
  const { r, c } = state.selectedCell;
  const activeWord = findWordAt(r, c, state.direction);

  if (/^[a-zA-Z]$/.test(e.key)) {
    e.preventDefault();
    state.userGrid[r][c] = e.key.toUpperCase();
    state.cellFlags[r][c] = "";
    moveAlongWord(activeWord, r, c, 1);
    renderPlayView();
  } else if (e.key === "Backspace") {
    e.preventDefault();
    if (state.userGrid[r][c]) {
      state.userGrid[r][c] = "";
      state.cellFlags[r][c] = "";
    } else {
      moveAlongWord(activeWord, r, c, -1);
      const nr = state.selectedCell.r;
      const nc = state.selectedCell.c;
      state.userGrid[nr][nc] = "";
      state.cellFlags[nr][nc] = "";
    }
    renderPlayView();
  } else if (e.key === " " || e.key === "Tab") {
    e.preventDefault();
    const altDir = state.direction === "across" ? "down" : "across";
    if (findWordAt(r, c, altDir)) state.direction = altDir;
    renderPlayView();
  } else if (["ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp"].includes(e.key)) {
    e.preventDefault();
    const dr = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    const dc = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    let nr = r + dr;
    let nc = c + dc;
    while (nr >= 0 && nr < p.size && nc >= 0 && nc < p.size && p.grid[nr][nc] === "#") {
      nr += dr;
      nc += dc;
    }
    if (nr >= 0 && nr < p.size && nc >= 0 && nc < p.size) {
      state.selectedCell = { r: nr, c: nc };
      if (dc !== 0 && findWordAt(nr, nc, "across")) state.direction = "across";
      if (dr !== 0 && findWordAt(nr, nc, "down")) state.direction = "down";
      renderPlayView();
    }
  }
}

function moveAlongWord(word, r, c, step) {
  if (!word) return;
  const cells = wordCells(word);
  const idx = cells.findIndex((cell) => cell.r === r && cell.c === c);
  const next = cells[idx + step];
  if (next) state.selectedCell = { r: next.r, c: next.c };
}

function checkActiveWord() {
  if (!state.selectedCell) return;
  const word = findWordAt(state.selectedCell.r, state.selectedCell.c, state.direction);
  if (!word) return;
  wordCells(word).forEach(({ r, c }, i) => {
    const val = state.userGrid[r][c];
    if (!val) return;
    state.cellFlags[r][c] = val === word.answer[i] ? "correct" : "wrong";
  });
  renderPlayView();
}

function revealSelectedLetter() {
  if (!state.selectedCell) return;
  const { r, c } = state.selectedCell;
  const p = state.currentPuzzle;
  state.userGrid[r][c] = p.grid[r][c];
  state.cellFlags[r][c] = "correct";
  renderPlayView();
}

function checkAllWords() {
  const p = state.currentPuzzle;
  if (!p) return;
  for (let r = 0; r < p.size; r++) {
    for (let c = 0; c < p.size; c++) {
      if (p.grid[r][c] !== "#" && state.userGrid[r][c]) {
        state.cellFlags[r][c] = state.userGrid[r][c] === p.grid[r][c] ? "correct" : "wrong";
      }
    }
  }
  renderPlayView();
}

function showWinModal() {
  const p = state.currentPuzzle;
  const m = Math.floor(state.timerSeconds / 60);
  const s = state.timerSeconds % 60;
  $("winSub").textContent = `Completed ${p.id} in ${m}m ${String(s).padStart(2, "0")}s.`;
  const bench = $("winBenchmarks");
  bench.innerHTML = "";
  if (p.plays.length) {
    for (const pl of p.plays) {
      const box = document.createElement("div");
      box.className = "bench-box";
      box.innerHTML = `<span>${PERSONA_META[pl.persona].label}</span><strong>${pl.words_solved}/8</strong>`;
      bench.appendChild(box);
    }
    $("btnModalReplay").classList.remove("hidden");
  } else {
    $("btnModalReplay").classList.add("hidden");
  }
  $("winModal").classList.remove("hidden");
}

/* ---------------- Tab 2: AI Replay ---------------- */

function stopReplayTimer() {
  if (state.replayTimer) {
    clearInterval(state.replayTimer);
    state.replayTimer = null;
  }
  $("btnReplayPlay").textContent = "▶ Play";
}

function toggleReplayPlay() {
  if (state.replayTimer) {
    stopReplayTimer();
    return;
  }
  const p = state.currentPuzzle;
  const play = p?.plays.find((x) => x.persona === state.activePersona);
  if (!play) return;
  if (state.replayStep >= play.attempts.length) state.replayStep = 0;

  $("btnReplayPlay").textContent = "⏸ Pause";
  state.replayTimer = setInterval(() => {
    if (!stepReplay()) stopReplayTimer();
  }, 850);
}

function stepReplay() {
  const play = state.currentPuzzle?.plays.find((x) => x.persona === state.activePersona);
  if (!play || state.replayStep >= play.attempts.length) return false;
  state.replayStep++;
  renderReplayView();
  return state.replayStep < play.attempts.length;
}

function renderReplayView() {
  const p = state.currentPuzzle;
  if (!p || !p.plays.length) {
    $("replayUnavailable").classList.remove("hidden");
    $("replayContent").classList.add("hidden");
    return;
  }
  $("replayUnavailable").classList.add("hidden");
  $("replayContent").classList.remove("hidden");

  // Persona buttons
  const sw = $("personaSwitcher");
  sw.innerHTML = "";
  for (const pl of p.plays) {
    const meta = PERSONA_META[pl.persona];
    const btn = document.createElement("button");
    btn.className = "persona-btn" + (pl.persona === state.activePersona ? " active" : "");
    btn.textContent = `${meta.label} (${pl.words_solved}/8)`;
    btn.addEventListener("click", () => {
      stopReplayTimer();
      state.activePersona = pl.persona;
      state.replayStep = 0;
      renderReplayView();
    });
    sw.appendChild(btn);
  }

  const play = p.plays.find((x) => x.persona === state.activePersona) || p.plays[0];
  const wordsById = Object.fromEntries(p.words.map((w) => [w.id, w]));
  const limit = PERSONA_META[play.persona].limit;

  const board = p.grid.map((row) => row.split("").map((ch) => (ch === "#" ? "#" : "")));
  const flags = p.grid.map((row) => row.split("").map(() => ""));
  let solved = 0;
  let streak = 0;

  const logEl = $("replayLog");
  logEl.innerHTML = "";
  play.attempts.forEach((a, idx) => {
    const w = wordsById[a.word];
    const hit = w && a.guess === w.answer;
    const isDone = idx < state.replayStep;

    if (isDone && w) {
      if (hit) {
        solved++;
        streak = 0;
        wordCells(w).forEach(({ r, c }, i) => {
          board[r][c] = w.answer[i];
          flags[r][c] = "correct";
        });
      } else {
        streak++;
        if (idx === state.replayStep - 1) {
          wordCells(w).forEach(({ r, c }) => {
            if (!board[r][c]) flags[r][c] = "wrong";
          });
        }
      }
    }

    const li = document.createElement("li");
    li.className = "attempt-row" + (isDone ? ` done ${hit ? "hit" : "miss"}` : "");
    li.innerHTML = `<span><strong>${a.word}</strong> · ${w ? w.topic.replace("_", " ") : ""}</span><span class="attempt-guess">${a.guess || "PASS"}</span>`;
    logEl.appendChild(li);
  });

  $("replaySolved").textContent = `${solved} / ${p.words.length}`;
  $("replayStreak").textContent = `${streak} / ${limit}`;
  $("replayStatus").textContent =
    state.replayStep === 0
      ? "Ready"
      : streak >= limit
      ? "Gave Up"
      : state.replayStep === play.attempts.length
      ? "Finished"
      : "Playing";

  const gridEl = $("replayGrid");
  gridEl.style.gridTemplateColumns = `repeat(${p.size}, 1fr)`;
  gridEl.innerHTML = "";
  const numMap = buildNumberMap(p);
  for (let r = 0; r < p.size; r++) {
    for (let c = 0; c < p.size; c++) {
      const div = document.createElement("div");
      div.className = "cell";
      if (p.grid[r][c] === "#") {
        div.classList.add("block");
      } else {
        if (flags[r][c]) div.classList.add(flags[r][c]);
        const num = numMap.get(`${r},${c}`);
        if (num !== undefined) {
          const s = document.createElement("span");
          s.className = "cell-num";
          s.textContent = num;
          div.appendChild(s);
        }
        const l = document.createElement("span");
        l.className = "cell-letter";
        l.textContent = board[r][c];
        div.appendChild(l);
      }
      gridEl.appendChild(div);
    }
  }
}

/* ---------------- Tab 3: How It Learns ---------------- */

function renderLearningTab() {
  const logs = state.improvementLog || [];
  if (!logs.length) return;

  const first = logs[0];
  const best = logs.reduce((a, b) => (b.diagnosis.band_loss_total < a.diagnosis.band_loss_total ? b : a), logs[0]);
  const rolledBack = logs.some((r) => r.rolled_back_to_best);

  $("learnKpis").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Initial Band Loss (v0)</div>
      <div class="kpi-value">${first.diagnosis.band_loss_total.toFixed(1)}</div>
      <div class="kpi-sub">Round 1 · ${first.news_date}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Best Band Loss</div>
      <div class="kpi-value" style="color: var(--emerald)">${best.diagnosis.band_loss_total.toFixed(1)}</div>
      <div class="kpi-sub">Round ${best.round_number} (Policy v${best.policy_version_used})</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Unattended Rounds</div>
      <div class="kpi-value">${logs.length}</div>
      <div class="kpi-sub">Frozen Player · Zero manual edits</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Rollback Guard</div>
      <div class="kpi-value">${rolledBack ? "Triggered" : "Standby"}</div>
      <div class="kpi-sub">${rolledBack ? "Reverted to best policy automatically" : "No sharp regression"}</div>
    </div>
  `;

  renderLearningChart(logs);
  renderRoundTimeline(logs);

  if (state.ablation) {
    $("ablationCard").classList.remove("hidden");
    const b = state.ablation.baseline_v0;
    const f = state.ablation.final_v5;
    const rows = [
      ["Sports avg solved", b.sports_avg, f.sports_avg],
      ["Entertainment avg solved", b.entertainment_avg, f.entertainment_avg],
      ["Current affairs avg solved", b.current_affairs_avg, f.current_affairs_avg],
      ["Overall avg solved", b.overall_avg, f.overall_avg],
      ["Target-band hit rate (5–6)", b.target_band_hit_rate, f.target_band_hit_rate],
      ["Avg band loss", b.avg_band_loss, f.avg_band_loss],
      ["Avg total loss", b.avg_total_loss, f.avg_total_loss],
    ];
    $("ablationTableWrap").innerHTML = `
      <table class="ablation-table">
        <thead><tr><th>Metric</th><th>Baseline v0</th><th>Final v5</th><th>Delta</th></tr></thead>
        <tbody>
          ${rows
            .map(([label, bv, fv]) => {
              const d = (fv - bv).toFixed(3).replace(/\.?0+$/, "");
              const sign = fv - bv > 0 ? "+" : "";
              return `<tr><td>${label}</td><td>${bv}</td><td><strong>${fv}</strong></td><td>${sign}${d}</td></tr>`;
            })
            .join("")}
        </tbody>
      </table>`;
  }
}

function renderLearningChart(logs) {
  const W = 760, H = 260, padL = 46, padR = 24, padT = 20, padB = 38;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const xFor = (i) => padL + (logs.length === 1 ? plotW / 2 : (i / (logs.length - 1)) * plotW);
  const yFor = (val) => padT + plotH - (val / 8) * plotH;

  // Shaded target band 5..6
  const y6 = yFor(6);
  const y5 = yFor(5);

  const series = [
    { key: "sports_fan", color: "#d95d39" },
    { key: "entertainment_fan", color: "#3b82f6" },
    { key: "current_affairs_fan", color: "#8b5cf6" },
  ];

  const gridLines = [0, 2, 4, 5, 6, 8]
    .map(
      (v) =>
        `<line x1="${padL}" y1="${yFor(v)}" x2="${W - padR}" y2="${yFor(v)}" stroke="currentColor" stroke-opacity="0.12" />` +
        `<text x="${padL - 10}" y="${yFor(v) + 4}" text-anchor="end" font-size="11" fill="currentColor" opacity="0.65">${v}</text>`
    )
    .join("");

  const xLabels = logs
    .map(
      (r, i) =>
        `<text x="${xFor(i)}" y="${H - 12}" text-anchor="middle" font-size="11.5" font-weight="600" fill="currentColor" opacity="0.75">R${r.round_number} (v${r.policy_version_used})</text>`
    )
    .join("");

  const paths = series
    .map(({ key, color }) => {
      const pts = logs.map((r, i) => {
        const pm = r.diagnosis.persona_metrics.find((m) => m.persona === key);
        return { x: xFor(i), y: yFor(pm ? pm.words_solved : 0), v: pm ? pm.words_solved : 0 };
      });
      const d = pts.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
      const dots = pts
        .map((p) => `<circle cx="${p.x}" cy="${p.y}" r="5" fill="${color}" stroke="#fff" stroke-width="2"><title>${key}: ${p.v}/8</title></circle>`)
        .join("");
      return `<path d="${d}" fill="none" stroke="${color}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />${dots}`;
    })
    .join("");

  $("learningChart").innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Persona scores across 5 rounds">
      <rect x="${padL}" y="${y6}" width="${plotW}" height="${y5 - y6}" fill="#1f7a5a" opacity="0.14" rx="4" />
      <text x="${W - padR - 6}" y="${y6 + 13}" text-anchor="end" font-size="10.5" font-weight="700" fill="#1f7a5a">TARGET BAND (5–6)</text>
      ${gridLines}
      ${xLabels}
      ${paths}
    </svg>`;
}

function renderRoundTimeline(logs) {
  const wrap = $("roundTimeline");
  wrap.innerHTML = "";
  for (const r of logs) {
    const byP = Object.fromEntries(r.diagnosis.persona_metrics.map((m) => [m.persona, m.words_solved]));
    const tags = Object.keys(r.applied_changes || {}).map((k) => `<span class="tl-tag">${k}</span>`).join("");
    const el = document.createElement("div");
    el.className = "tl-item";
    el.innerHTML = `
      <div class="tl-head">
        <span class="tl-title">Round ${r.round_number} · ${r.news_date} · v${r.policy_version_used} → v${r.next_policy_version}${r.rolled_back_to_best ? " (rollback→best)" : ""}</span>
        <span class="tl-scores">S:${byP.sports_fan}/8 · E:${byP.entertainment_fan}/8 · C:${byP.current_affairs_fan}/8 · Loss:${r.diagnosis.band_loss_total.toFixed(1)}</span>
      </div>
      <p class="tl-rationale">${r.reflection.rationale}</p>
      <div class="tl-tags">${tags}</div>`;
    wrap.appendChild(el);
  }
}

init();
