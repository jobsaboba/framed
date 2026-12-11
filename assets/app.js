/* global FRAMED_DATA */
(function () {
  "use strict";

  const DATA = window.FRAMED_DATA;
  if (!DATA) {
    document.body.innerHTML = "<p style='padding:40px;font-family:sans-serif'>Framed data failed to load.</p>";
    return;
  }

  const STORE_KEY = `framed:${DATA.date}:v1`;
  const SECTION_LABELS = {
    hard: "1. Hard Form & Conditions",
    intent: "2. Yard & Jockey Intent",
    shape: "3. Pack Tactics & Race Shape",
    paddock: "4. Live Paddock Check",
  };
  const SECTION_POINTS = { hard: 4, intent: 3, shape: 3, paddock: 2 };
  const MEDALS = [
    { key: "gold", label: "Gold", rank: 1 },
    { key: "silver", label: "Silver", rank: 2 },
    { key: "bronze", label: "Bronze", rank: 3 },
  ];
  const CRITERIA_BLURB = {
    form: "Top 3 in the last three starts, or a valid excuse (U, B, F, P, R).",
    track: "Course winner or today's-trip winner; placed at both counts as suited.",
    ground: "Proven win or place on today's exact going band.",
    weight: "Fair/well-treated on weight-for-rating vs the field; class edge in non-handicaps.",
    stable: "Hot trainer flag or strong 14-day win/place record.",
    jockey: "Stable #1, hot-jockey flag, elite 180-day strike rate or strong combo.",
    routine: "Fit 14–60 day return, or a genuine travelling companion with a fresh return.",
    pace: "Running style fits the projected pace shape and field size.",
    air: "Draw/space to avoid traffic; front/prominent types get credit in big jumps fields.",
    gear: "Blinkers, cheekpieces or tongue-tie — first-time or proven.",
    cool: "Calm walk, pricked ears, no heavy white sweat. Manual paddock point.",
    settled: "Quiet beside the groom, unfazed by crowd noise. Manual paddock point.",
  };
  const STYLE_LABEL = { front: "Front", prominent: "Prominent", "hold-up": "Hold-up", unknown: "Neutral" };

  const state = {
    tab: "podiums",
    meeting: "all",
    includeIreland: false,
    query: "",
    shortlistOnly: false,
    expandedRaces: new Set(),
    checks: {},
    reviewed: {},
    drawer: null,
  };

  let clockTimer = null;
  let drawerCloseTimer = null;

  // ---------------------------------------------------------------------------
  // helpers
  // ---------------------------------------------------------------------------
  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtDate(value) {
    try {
      const d = new Date(`${value}T12:00:00`);
      return d.toLocaleDateString("en-GB", {
        weekday: "long", day: "numeric", month: "long", year: "numeric",
      });
    } catch (err) {
      return value;
    }
  }

  function timeToMinutes(time) {
    const m = /^(\d{1,2}):(\d{2})$/.exec(time || "");
    if (!m) return null;
    return Number(m[1]) * 60 + Number(m[2]);
  }

  function raceDate(race) {
    const m = timeToMinutes(race.time);
    if (m == null) return null;
    const d = new Date(`${DATA.date}T00:00:00`);
    d.setMinutes(m);
    return d;
  }

  function minutesUntil(race) {
    const off = raceDate(race);
    if (!off) return null;
    return (off.getTime() - Date.now()) / 60000;
  }

  function isToday() {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    const d = String(now.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}` === DATA.date;
  }

  function minutesLabel(mins) {
    if (mins == null) return "";
    if (mins < -1) return "off";
    if (Math.abs(mins) < 1) return "off now";
    if (mins < 60) return `in ${Math.max(0, Math.round(mins))}m`;
    const h = Math.floor(mins / 60);
    const m = Math.round(mins % 60);
    return `in ${h}h ${String(m).padStart(2, "0")}m`;
  }

  function scoreFor(horse) {
    const checks = state.checks[horse.__raceId] && state.checks[horse.__raceId][horse.id];
    const sections = { hard: 0, intent: 0, shape: 0, paddock: 0 };
    const detail = {};
    for (const crit of DATA.criteria) {
      const auto = horse.auto[crit.key] ? Number(horse.auto[crit.key].points) || 0 : 0;
      const manual = checks && Object.prototype.hasOwnProperty.call(checks, crit.key);
      const points = manual ? (checks[crit.key] ? 1 : 0) : auto;
      detail[crit.key] = {
        points,
        auto,
        manual,
        evidence: horse.auto[crit.key] ? horse.auto[crit.key].evidence : "",
      };
      sections[crit.section] += points;
    }
    const paper = sections.hard + sections.intent + sections.shape;
    const paddock = sections.paddock;
    const total = paper + paddock;
    const reviewed = Boolean(
      state.reviewed[horse.__raceId] && state.reviewed[horse.__raceId][horse.id]
    ) || Boolean(
      checks && Object.prototype.hasOwnProperty.call(checks, "cool")
      && Object.prototype.hasOwnProperty.call(checks, "settled")
    );
    return {
      detail,
      sections,
      paper,
      paddock,
      total,
      reviewed,
      shortlist: paper >= DATA.thresholds.shortlist,
      back: total >= DATA.thresholds.back && reviewed,
    };
  }

  function rankedRunners(race) {
    return race.runners
      .map((horse) => {
        horse.__raceId = race.id;
        return { horse, score: scoreFor(horse) };
      })
      .sort((a, b) => {
        if (b.score.total !== a.score.total) return b.score.total - a.score.total;
        if (b.score.paper !== a.score.paper) return b.score.paper - a.score.paper;
        if ((b.horse.stars || 0) !== (a.horse.stars || 0)) return (b.horse.stars || 0) - (a.horse.stars || 0);
        const ao = a.horse.oddsDec == null ? 999 : a.horse.oddsDec;
        const bo = b.horse.oddsDec == null ? 999 : b.horse.oddsDec;
        if (ao !== bo) return ao - bo;
        return (a.horse.cloth || 99) - (b.horse.cloth || 99);
      });
  }

  function visibleMeetings() {
    return DATA.meetings
      .filter((m) => state.includeIreland || m.uk)
      .slice()
      .sort((a, b) => {
        const at = Math.min(...DATA.races.filter((r) => r.meeting === a.name).map((r) => timeToMinutes(r.time) || 9999));
        const bt = Math.min(...DATA.races.filter((r) => r.meeting === b.name).map((r) => timeToMinutes(r.time) || 9999));
        return at - bt;
      });
  }

  function filteredRaces() {
    const q = state.query.trim().toLowerCase();
    return DATA.races
      .filter((race) => state.includeIreland || race.uk)
      .filter((race) => state.meeting === "all" || race.meeting === state.meeting)
      .filter((race) => {
        if (!q) return true;
        if (race.name.toLowerCase().includes(q)) return true;
        if (race.meeting.toLowerCase().includes(q)) return true;
        return race.runners.some((h) =>
          h.name.toLowerCase().includes(q)
          || h.jockey.toLowerCase().includes(q)
          || h.trainer.toLowerCase().includes(q)
        );
      })
      .filter((race) => {
        if (!state.shortlistOnly) return true;
        return rankedRunners(race).some((x) => x.score.paper >= DATA.thresholds.shortlist);
      })
      .sort((a, b) => {
        const at = timeToMinutes(a.time) || 0;
        const bt = timeToMinutes(b.time) || 0;
        if (at !== bt) return at - bt;
        return a.meeting.localeCompare(b.meeting);
      });
  }

  function scopeStats() {
    const races = DATA.races.filter((r) => state.includeIreland || r.uk);
    let runners = 0;
    let shortlists = 0;
    let goldShortlist = 0;
    for (const race of races) {
      for (const horse of race.runners) {
        horse.__raceId = race.id;
        runners += 1;
        if (scoreFor(horse).paper >= DATA.thresholds.shortlist) shortlists += 1;
      }
      const gold = rankedRunners(race)[0];
      if (gold && gold.score.paper >= DATA.thresholds.shortlist) goldShortlist += 1;
    }
    return {
      races: races.length,
      runners,
      shortlists,
      goldShortlist,
      meetings: new Set(races.map((r) => r.meeting)).size,
    };
  }

  function saveState() {
    try {
      localStorage.setItem(STORE_KEY, JSON.stringify({
        checks: state.checks,
        reviewed: state.reviewed,
      }));
    } catch (err) {
      /* localStorage can be blocked under file:// in some browsers */
    }
  }

  function loadState() {
    try {
      const raw = localStorage.getItem(STORE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") {
        state.checks = parsed.checks && typeof parsed.checks === "object" ? parsed.checks : {};
        state.reviewed = parsed.reviewed && typeof parsed.reviewed === "object" ? parsed.reviewed : {};
      }
    } catch (err) {
      /* ignore corrupt state */
    }
  }

  function ensureCheck(raceId, horseId) {
    if (!state.checks[raceId]) state.checks[raceId] = {};
    if (!state.checks[raceId][horseId]) state.checks[raceId][horseId] = {};
    return state.checks[raceId][horseId];
  }

  function setReview(raceId, horseId, value) {
    if (!state.reviewed[raceId]) state.reviewed[raceId] = {};
    if (value) state.reviewed[raceId][horseId] = true;
    else delete state.reviewed[raceId][horseId];
  }

  function findRace(raceId) {
    return DATA.races.find((r) => r.id === String(raceId));
  }

  function findHorse(race, horseId) {
    return race && race.runners.find((h) => h.id === String(horseId));
  }

  function tagHtml(score, horse) {
    const tags = [];
    if (score.shortlist) tags.push('<span class="tag shortlist">Shortlist</span>');
    if (score.back) tags.push('<span class="tag back">Back</span>');
    else if (score.reviewed && score.total >= DATA.thresholds.back) {
      tags.push('<span class="tag final">8+ but no back</span>');
    }
    if (!score.shortlist) tags.push('<span class="tag cold">Below 6</span>');
    if (horse.status === "DOUBTFUL") tags.push('<span class="tag doubtful">Doubtful</span>');
    return tags.join("");
  }

  function medalClass(medal) {
    return medal ? medal : "";
  }

  // ---------------------------------------------------------------------------
  // header / intro
  // ---------------------------------------------------------------------------
  function renderHeader() {
    document.getElementById("dateLine").textContent = fmtDate(DATA.date);
    const stats = scopeStats();
    const visible = DATA.races.filter((r) => state.includeIreland || r.uk);
    const upcoming = visible
      .map((r) => ({ r, m: minutesUntil(r) }))
      .filter((x) => x.m != null && x.m > -10)
      .sort((a, b) => a.m - b.m)[0];
    const nextOff = document.getElementById("nextOff");
    if (upcoming && isToday()) {
      nextOff.textContent = `Next off · ${upcoming.r.time} ${upcoming.r.meeting} · ${minutesLabel(upcoming.m)}`;
    } else if (isToday()) {
      nextOff.textContent = "Today's card · check times";
    } else {
      nextOff.textContent = `Card · ${DATA.date}`;
    }
    const ticker = document.getElementById("ticker");
    ticker.innerHTML = [
      `<strong>${stats.races}</strong> races`,
      `<strong>${stats.runners}</strong> runners scored`,
      `<strong>${stats.shortlists}</strong> paper shortlists (6+)`,
      `<strong>${stats.goldShortlist}</strong> gold picks at 6+`,
      state.includeIreland ? "Dundalk included" : "UK only · Dundalk excluded",
      `Data: ${esc(DATA.source)}`,
    ].join(" · ");
    document.getElementById("introStats").innerHTML = [
      statCard(stats.races, "races in frame"),
      statCard(stats.runners, "runners scored"),
      statCard(stats.shortlists, "paper shortlists"),
      statCard(stats.goldShortlist, "gold picks 6+"),
    ].join("");
    document.getElementById("footerMeta").textContent = `Data: ${DATA.source} · ${DATA.stats.historyDays} settled days of local results · generated ${DATA.generated.replace("T", " ").slice(0, 16)}`;
  }

  function statCard(value, label) {
    return `<div class="intro-stat"><strong>${value}</strong><span>${esc(label)}</span></div>`;
  }

  function renderMedalStats() {
    const stats = scopeStats();
    document.getElementById("medalStats").innerHTML = [
      statCard(stats.races * 3, "medals awarded"),
      statCard(stats.goldShortlist, "gold picks 6+"),
      statCard(stats.shortlists, "paper shortlists"),
      statCard(stats.meetings, "meetings"),
    ].join("");
  }

  // ---------------------------------------------------------------------------
  // filters
  // ---------------------------------------------------------------------------
  function renderMeetingChips() {
    const meetings = visibleMeetings();
    const total = DATA.races.filter((r) => state.includeIreland || r.uk).length;
    const html = [
      `<button class="chip ${state.meeting === "all" ? "is-active" : ""}" data-action="meeting" data-meeting="all">All meetings <small>${total}</small></button>`,
      ...meetings.map((m) =>
        `<button class="chip ${state.meeting === m.name ? "is-active" : ""}" data-action="meeting" data-meeting="${esc(m.name)}">${esc(m.name)} <small>${m.races}</small></button>`
      ),
    ];
    document.getElementById("meetingChips").innerHTML = html.join("");
  }

  // ---------------------------------------------------------------------------
  // race cards
  // ---------------------------------------------------------------------------
  function renderRaceList() {
    const races = filteredRaces();
    const list = document.getElementById("raceList");
    const empty = document.getElementById("emptyState");
    if (!races.length) {
      list.innerHTML = "";
      empty.hidden = false;
      return;
    }
    empty.hidden = true;
    const grouped = new Map();
    for (const race of races) {
      if (!grouped.has(race.meeting)) grouped.set(race.meeting, []);
      grouped.get(race.meeting).push(race);
    }
    const names = visibleMeetings()
      .map((m) => m.name)
      .filter((name) => grouped.has(name));
    list.innerHTML = names.map((name) => {
      const meeting = DATA.meetings.find((m) => m.name === name);
      const meetingRaces = grouped.get(name);
      const going = meeting ? meeting.going : meetingRaces[0].going;
      return `
        <section class="meeting-block" aria-label="${esc(name)}">
          <div class="meeting-head">
            <h2>${esc(name)}</h2>
            <div class="meeting-meta">${esc(meeting && meeting.countryLong ? meeting.countryLong : "")} · <strong>${esc(going)}</strong> · ${meetingRaces.length} races</div>
          </div>
          ${meetingRaces.map(renderRaceCard).join("")}
        </section>`;
    }).join("");
  }

  function renderRaceCard(race) {
    const ranked = rankedRunners(race);
    const podium = ranked.slice(0, 3);
    const qualifiers = ranked.filter((x) => x.score.paper >= DATA.thresholds.shortlist).length;
    const paddockNow = isToday() && (() => {
      const m = minutesUntil(race);
      return m != null && m <= 15 && m > -2;
    })();
    const expanded = state.expandedRaces.has(race.id);
    const topScore = podium[0] ? podium[0].score.paper : 0;
    const note = qualifiers
      ? `<strong>${qualifiers}</strong> of ${ranked.length} runners make the 6+ paper shortlist.`
      : `No runner reaches the 6+ paper shortlist; the medal is still the top-ranked frame.`;
    return `
      <article class="race-card ${paddockNow ? "paddock-now" : ""}" data-race="${esc(race.id)}">
        <header class="race-head">
          <div class="race-time">${esc(race.time)}<small>${esc(race.meeting)}</small></div>
          <div>
            <h3 class="race-name">${esc(race.name)}</h3>
            <div class="race-meta">
              <span>${esc(race.meeting)}</span><span class="dot">·</span>
              <span>Class ${esc(race.class || "—")}</span><span class="dot">·</span>
              <span>${esc(race.distance || "")}</span><span class="dot">·</span>
              <span>${ranked.length} runners</span><span class="dot">·</span>
              <span>Going: ${esc(race.going)}</span>
            </div>
          </div>
          <div class="race-shape">
            <strong>Race shape</strong>
            ${esc(race.paceLabel)}<br>
            <span class="shape-pill">${race.frontCount} front · ${race.promCount} prominent</span>
          </div>
          <div class="race-actions">
            ${paddockNow ? '<span class="paddock-flag">Paddock window</span>' : ""}
            <button class="ghost-btn" data-action="toggle-runners" data-race="${esc(race.id)}" aria-expanded="${expanded}">${expanded ? "Hide runners" : "All runners"}</button>
            <span class="qual-count">Top paper ${topScore}/10</span>
          </div>
        </header>
        <div class="podium">
          ${podium.map((entry, index) => renderPodiumCard(race, entry, index)).join("")}
        </div>
        <div class="race-note">
          <span class="note-text">${note}</span>
          <button class="link-btn" data-action="open-horse" data-race="${esc(race.id)}" data-horse="${esc(podium[0] ? podium[0].horse.id : "")}">Open gold card →</button>
        </div>
        ${expanded ? renderRunnersPanel(race, ranked) : ""}
      </article>`;
  }

  function renderPodiumCard(race, entry, index) {
    const { horse, score } = entry;
    const meta = MEDALS[index] || MEDALS[0];
    return `
      <button class="podium-card ${meta.key}" data-action="open-horse" data-race="${esc(race.id)}" data-horse="${esc(horse.id)}" aria-label="Open ${esc(horse.name)} scorecard">
        <div class="podium-top">
          <div class="medal-badge">
            <span class="medal-disc">${meta.rank}</span>
            <span class="medal-label">${meta.label}</span>
          </div>
          <div class="podium-score">
            <strong>${score.paper}</strong>
            <span>${score.reviewed ? `final ${score.total}/12` : "/10 paper"}</span>
          </div>
        </div>
        <div class="podium-horse">${esc(horse.name)}</div>
        <div class="podium-sub">${esc(horse.trainer)} · ${esc(horse.jockey)}</div>
        <div class="tag-row">${tagHtml(score, horse)}</div>
        <div class="podium-foot">
          <span class="podium-odds">${esc(horse.odds || "—")}</span>
          <span class="podium-people">${esc(horse.form || "no form")} · ${horse.days == null ? "—" : `${horse.days}d`}</span>
        </div>
      </button>`;
  }

  function renderRunnersPanel(race, ranked) {
    return `
      <div class="runners-panel">
        <table class="runners-table">
          <thead>
            <tr>
              <th>#</th><th>Horse</th><th>Paper</th><th>Odds</th><th>Form</th><th>Jockey / trainer</th><th>Status</th>
            </tr>
          </thead>
          <tbody>
            ${ranked.map((entry, index) => renderRunnerRow(race, entry, index)).join("")}
          </tbody>
        </table>
        <div class="table-hint">Click any runner for the full 12-point card. Paddock points are added in the drawer.</div>
      </div>`;
  }

  function renderRunnerRow(race, entry, index) {
    const { horse, score } = entry;
    const rank = index < 3 ? ["gold", "silver", "bronze"][index] : null;
    const ringClass = rank ? `${rank}-ring` : "";
    const denom = score.reviewed ? 12 : 10;
    const numerator = score.reviewed ? score.total : score.paper;
    const pct = Math.max(0, Math.min(100, Math.round((numerator / denom) * 100)));
    const status = horse.status === "DOUBTFUL"
      ? '<span class="mini-tag doubtful">Doubtful</span>'
      : (score.back ? '<span class="mini-tag back">Back</span>' : score.shortlist ? '<span class="mini-tag shortlist">6+</span>' : "");
    return `
      <tr data-action="open-horse" data-race="${esc(race.id)}" data-horse="${esc(horse.id)}" tabindex="0" role="button" aria-label="Open ${esc(horse.name)} scorecard">
        <td class="rank-cell">${rank ? `<span class="medal-rank ${rank}">${index + 1}</span>` : esc(index + 1)}</td>
        <td class="horse-cell"><strong>${esc(horse.name)}</strong><span>${esc(horse.trainer)}</span></td>
        <td class="score-cell">
          <div class="score-ring ${ringClass}" style="--pct:${pct}"><span>${score.paper}</span></div>
          <span class="final-mini">${score.reviewed ? `final ${score.total}/12` : "paper /10"}</span>
        </td>
        <td class="odds-cell">${esc(horse.odds || "—")}</td>
        <td class="form-cell">${esc(horse.form || "—")}</td>
        <td class="people-cell"><strong>${esc(horse.jockey)}</strong>${esc(horse.trainer)}</td>
        <td class="status-cell">${status}</td>
      </tr>`;
  }

  // ---------------------------------------------------------------------------
  // medal board
  // ---------------------------------------------------------------------------
  function medalEntries() {
    const races = filteredRaces();
    return races.map((race) => {
      const ranked = rankedRunners(race).slice(0, 3);
      return { race, ranked };
    });
  }

  function renderMedalBoard() {
    const rows = medalEntries();
    const board = document.getElementById("medalBoard");
    board.innerHTML = MEDALS.map((medal, medalIndex) => {
      const entries = [];
      for (const row of rows) {
        const entry = row.ranked[medalIndex];
        if (entry) entries.push({ race: row.race, ...entry });
      }
      return `
        <section class="medal-column ${medal.key}" aria-label="${medal.label} list">
          <header class="medal-column-head">
            <h2>${medal.label}</h2>
            <p>${medal.rank === 1 ? "First pick in every race" : medal.rank === 2 ? "Second pick in every race" : "Third pick in every race"} · ${entries.length}</p>
          </header>
          <div class="medal-list">
            ${entries.length ? entries.map((entry) => renderMedalEntry(entry)).join("") : '<div class="medal-empty">No races in this filter.</div>'}
          </div>
        </section>`;
    }).join("");
  }

  function renderMedalEntry(entry) {
    const { race, horse, score } = entry;
    const scoreText = score.reviewed ? `${score.total}/12` : `${score.paper}/10`;
    return `
      <button class="medal-entry" data-action="open-horse" data-race="${esc(race.id)}" data-horse="${esc(horse.id)}">
        <div class="medal-entry-top">
          <span class="medal-entry-time"><strong>${esc(race.time)}</strong> · ${esc(race.meeting)}</span>
          <span class="medal-entry-score">${scoreText}</span>
        </div>
        <div class="medal-entry-horse">${esc(horse.name)}</div>
        <div class="medal-entry-sub">${esc(horse.odds || "—")} · ${esc(horse.jockey)} / ${esc(horse.trainer)}</div>
        <div class="medal-entry-tags">${tagHtml(score, horse)}</div>
      </button>`;
  }

  // ---------------------------------------------------------------------------
  // drawer
  // ---------------------------------------------------------------------------
  function openDrawer(raceId, horseId) {
    const race = findRace(raceId);
    const horse = findHorse(race, horseId);
    if (!race || !horse) return;
    state.drawer = { raceId: race.id, horseId: horse.id };
    renderDrawer();
    const drawer = document.getElementById("drawer");
    const backdrop = document.getElementById("drawerBackdrop");
    clearTimeout(drawerCloseTimer);
    drawer.hidden = false;
    backdrop.hidden = false;
    requestAnimationFrame(() => {
      drawer.classList.add("is-open");
      backdrop.classList.add("is-open");
    });
    document.body.style.overflow = "hidden";
    document.getElementById("drawerClose").focus({ preventScroll: true });
  }

  function closeDrawer() {
    const drawer = document.getElementById("drawer");
    const backdrop = document.getElementById("drawerBackdrop");
    drawer.classList.remove("is-open");
    backdrop.classList.remove("is-open");
    document.body.style.overflow = "";
    drawerCloseTimer = setTimeout(() => {
      drawer.hidden = true;
      backdrop.hidden = true;
    }, 260);
    state.drawer = null;
  }

  function renderDrawer() {
    if (!state.drawer) return;
    const race = findRace(state.drawer.raceId);
    const horse = findHorse(race, state.drawer.horseId);
    if (!race || !horse) return;
    horse.__raceId = race.id;
    const score = scoreFor(horse);
    document.getElementById("drawerRace").textContent = `${race.time} · ${race.meeting} · ${race.name}`;
    document.getElementById("drawerTitle").textContent = horse.name;
    document.getElementById("drawerSub").innerHTML = [
      horse.status === "DOUBTFUL" ? '<span class="tag doubtful">Doubtful</span>' : "",
      `Cloth ${esc(horse.cloth || "—")}`,
      horse.draw ? `Draw ${esc(horse.draw)}` : "No draw",
      `${esc(horse.odds || "—")}`,
      `Form ${esc(horse.form || "—")}`,
      horse.days == null ? "Days —" : `${horse.days}d`,
    ].filter(Boolean).join(" · ");
    const finalText = score.reviewed ? `${score.total}/12` : `${score.total}/12 provisional`;
    document.getElementById("drawerScore").innerHTML = `
      <div class="big-score"><strong>${score.paper}</strong><span>/10 paper</span></div>
      <div class="score-part"><strong>+${score.paddock}</strong>paddock (max 2)</div>
      <div class="score-part"><strong>${finalText}</strong>${score.reviewed ? "final, paddock in" : "add both paddock points"}</div>
      <div class="tag-row">${tagHtml(score, horse)}</div>`;

    const sections = ["hard", "intent", "shape", "paddock"];
    document.getElementById("drawerBody").innerHTML = sections.map((section) => {
      const crits = DATA.criteria.filter((c) => c.section === section);
      if (section === "paddock") {
        const rows = crits.map((crit) => renderCritRow(race, horse, score, crit, true)).join("");
        return `
          <section class="score-section">
            <div class="score-section-head"><h3>${SECTION_LABELS[section]}</h3><span>max ${SECTION_POINTS[section]} pts</span></div>
            <div class="paddock-box">
              <p class="paddock-hint">The live check is manual. Watch the horse walk, listen to the handler, then tick. Paddock opens ten minutes before the off.</p>
              ${rows}
            </div>
            <button class="ghost-btn" data-action="review-paddock" data-race="${esc(race.id)}" data-horse="${esc(horse.id)}">${score.reviewed ? "Paddock reviewed ✓" : "Mark both paddock points reviewed"}</button>
          </section>`;
      }
      return `
        <section class="score-section">
          <div class="score-section-head"><h3>${SECTION_LABELS[section]}</h3><span>max ${SECTION_POINTS[section]} pts</span></div>
          ${crits.map((crit) => renderCritRow(race, horse, score, crit, false)).join("")}
        </section>`;
    }).join("") + renderRecent(horse);
  }

  function renderCritRow(race, horse, score, crit, isPaddock) {
    const item = score.detail[crit.key];
    const on = item.points ? "on" : "";
    const tag = item.manual ? '<span class="crit-tag manual">Manual</span>' : '<span class="crit-tag auto">Auto</span>';
    const reset = item.manual && !isPaddock
      ? `<button class="crit-reset" data-action="reset-crit" data-race="${esc(race.id)}" data-horse="${esc(horse.id)}" data-key="${esc(crit.key)}">reset to auto</button>`
      : "";
    const label = isPaddock && !item.manual
      ? `${crit.label} — tap to award 1`
      : crit.label;
    return `
      <div class="crit-row">
        <button class="crit-toggle ${on} ${isPaddock ? "paddock" : ""}" data-action="toggle-crit" data-race="${esc(race.id)}" data-horse="${esc(horse.id)}" data-key="${esc(crit.key)}" aria-pressed="${item.points ? "true" : "false"}" aria-label="Toggle ${esc(crit.label)} point"></button>
        <div>
          <div class="crit-label">${esc(label)}</div>
          <div class="crit-evidence">${esc(item.evidence || CRITERIA_BLURB[crit.key] || "")}</div>
        </div>
        <div class="crit-tags">${tag}${reset}</div>
      </div>`;
  }

  function renderRecent(horse) {
    if (!horse.previous || !horse.previous.length) return "";
    const rows = horse.previous.slice(0, 5).map((run) => `
      <li>
        <span class="run-date">${esc(run.date || "")}</span>
        <span class="run-pos">${run.pos ? `${run.pos}` : "—"}</span>
        <span class="run-meta">${esc(run.course || "")} · ${esc(run.distance || "")} · ${esc(run.going || "")}</span>
        <span class="run-desc">${esc(run.desc || "")}</span>
      </li>`).join("");
    return `
      <details class="recent-runs">
        <summary>Last ${horse.previous.length} runs <span>${esc(horse.style ? STYLE_LABEL[horse.style] || horse.style : "")} style</span></summary>
        <ol>${rows}</ol>
      </details>`;
  }

  // ---------------------------------------------------------------------------
  // method
  // ---------------------------------------------------------------------------
  function renderMethod() {
    const cards = [
      { section: "hard", title: "Hard form & conditions", blurb: "The bedrock. Recent form, track and trip, the going, and the weights." },
      { section: "intent", title: "Yard & jockey intent", blurb: "Is the stable hot, is the rider the right one, and is the horse fresh or fit?" },
      { section: "shape", title: "Pack tactics & race shape", blurb: "Can the horse get the run of the race? Pace, draw and headgear." },
      { section: "paddock", title: "Live paddock check", blurb: "The final two points are yours. Ten minutes before the off, watch the horse." },
    ];
    document.getElementById("methodGrid").innerHTML = cards.map((card) => {
      const crits = DATA.criteria.filter((c) => c.section === card.section);
      return `
        <article class="method-card">
          <div class="points">${SECTION_POINTS[card.section]} points</div>
          <h2>${esc(card.title)}</h2>
          <p style="margin:0;color:var(--muted);font-size:11px;line-height:1.5">${esc(card.blurb)}</p>
          <ul class="method-list">
            ${crits.map((crit) => `<li><span class="dot">1</span><span><strong>${esc(crit.label)}.</strong> ${esc(CRITERIA_BLURB[crit.key])}</span></li>`).join("")}
          </ul>
        </article>`;
    }).join("");
  }

  // ---------------------------------------------------------------------------
  // events
  // ---------------------------------------------------------------------------
  function toggleCriterion(raceId, horseId, key) {
    const race = findRace(raceId);
    const horse = findHorse(race, horseId);
    if (!race || !horse) return;
    horse.__raceId = race.id;
    const checks = ensureCheck(race.id, horse.id);
    const auto = horse.auto[key] ? Number(horse.auto[key].points) || 0 : 0;
    const current = Object.prototype.hasOwnProperty.call(checks, key) ? (checks[key] ? 1 : 0) : auto;
    const next = current ? 0 : 1;
    if (key === "cool" || key === "settled") {
      checks[key] = next;
    } else if (next === auto) {
      delete checks[key];
    } else {
      checks[key] = next;
    }
    if (!Object.keys(checks).length) delete state.checks[race.id][horse.id];
    saveState();
    refreshAfterChange();
  }

  function resetCriterion(raceId, horseId, key) {
    const checks = state.checks[raceId] && state.checks[raceId][horseId];
    if (!checks) return;
    delete checks[key];
    if (!Object.keys(checks).length) delete state.checks[raceId][horseId];
    saveState();
    refreshAfterChange();
  }

  function resetHorse(raceId, horseId) {
    if (state.checks[raceId]) {
      delete state.checks[raceId][horseId];
      if (!Object.keys(state.checks[raceId]).length) delete state.checks[raceId];
    }
    if (state.reviewed[raceId]) {
      delete state.reviewed[raceId][horseId];
      if (!Object.keys(state.reviewed[raceId]).length) delete state.reviewed[raceId];
    }
    saveState();
    refreshAfterChange();
    showToast("Horse reset to auto.");
  }

  function reviewPaddock(raceId, horseId) {
    const checks = ensureCheck(raceId, horseId);
    if (!Object.prototype.hasOwnProperty.call(checks, "cool")) checks.cool = 0;
    if (!Object.prototype.hasOwnProperty.call(checks, "settled")) checks.settled = 0;
    setReview(raceId, horseId, true);
    saveState();
    refreshAfterChange();
    showToast("Paddock review marked. Final score is now live.");
  }

  function refreshAfterChange() {
    renderRaceList();
    renderMedalBoard();
    renderHeader();
    renderMedalStats();
    if (state.drawer) renderDrawer();
  }

  function resetAll() {
    if (!Object.keys(state.checks).length && !Object.keys(state.reviewed).length) {
      showToast("Nothing to reset.");
      return;
    }
    if (!window.confirm("Clear all your manual points and paddock reviews on this device?")) return;
    state.checks = {};
    state.reviewed = {};
    saveState();
    refreshAfterChange();
    showToast("All manual checks cleared.");
  }

  function copyMedals() {
    const lines = [`# Framed — ${fmtDate(DATA.date)}`, ""];
    const rows = medalEntries();
    for (const [medalIndex, medal] of MEDALS.entries()) {
      lines.push(`## ${medal.label}`);
      const entries = rows
        .map((row) => {
          const entry = row.ranked[medalIndex];
          return entry ? { race: row.race, ...entry } : null;
        })
        .filter(Boolean)
        .sort((a, b) => (timeToMinutes(a.race.time) || 0) - (timeToMinutes(b.race.time) || 0));
      if (!entries.length) {
        lines.push("- No runners in this filter.");
      } else {
        for (const entry of entries) {
          const s = entry.score;
          const score = s.reviewed ? `${s.total}/12 final` : `${s.paper}/10 paper`;
          lines.push(`- ${entry.race.time} ${entry.race.meeting} — **${entry.horse.name}** (${score}) @ ${entry.horse.odds || "—"} — ${entry.horse.jockey} / ${entry.horse.trainer}`);
        }
      }
      lines.push("");
    }
    const text = lines.join("\n");
    copyText(text).then(() => showToast("Medal list copied as markdown."))
      .catch(() => showToast("Could not copy — select the list manually."));
  }

  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(area);
    if (!ok) throw new Error("copy failed");
  }

  let toastTimer = null;
  function showToast(msg) {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.classList.add("is-visible");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("is-visible"), 2400);
  }

  function switchTab(tab) {
    state.tab = tab;
    document.querySelectorAll(".tab").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.tab === tab);
    });
    document.querySelectorAll(".view").forEach((view) => {
      view.classList.toggle("is-active", view.id === `view-${tab}`);
      view.hidden = view.id !== `view-${tab}`;
    });
    if (tab === "medals") renderMedalBoard();
    if (tab === "method") renderMethod();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function bindEvents() {
    document.addEventListener("click", (event) => {
      const actionEl = event.target.closest("[data-action]");
      if (!actionEl) {
        if (event.target.id === "drawerBackdrop") closeDrawer();
        return;
      }
      const action = actionEl.dataset.action;
      if (action === "open-horse") {
        openDrawer(actionEl.dataset.race, actionEl.dataset.horse);
      } else if (action === "toggle-runners") {
        const id = actionEl.dataset.race;
        if (state.expandedRaces.has(id)) state.expandedRaces.delete(id);
        else state.expandedRaces.add(id);
        renderRaceList();
      } else if (action === "meeting") {
        state.meeting = actionEl.dataset.meeting;
        renderMeetingChips();
        renderRaceList();
        renderMedalBoard();
      } else if (action === "toggle-crit") {
        toggleCriterion(actionEl.dataset.race, actionEl.dataset.horse, actionEl.dataset.key);
      } else if (action === "reset-crit") {
        resetCriterion(actionEl.dataset.race, actionEl.dataset.horse, actionEl.dataset.key);
      } else if (action === "review-paddock") {
        reviewPaddock(actionEl.dataset.race, actionEl.dataset.horse);
      } else if (action === "reset-horse") {
        if (state.drawer) resetHorse(state.drawer.raceId, state.drawer.horseId);
      }
    });

    document.querySelectorAll(".tab").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    document.getElementById("drawerClose").addEventListener("click", closeDrawer);
    document.getElementById("drawerBackdrop").addEventListener("click", closeDrawer);
    document.getElementById("drawerReset").addEventListener("click", () => {
      if (state.drawer) resetHorse(state.drawer.raceId, state.drawer.horseId);
    });
    document.getElementById("resetBtn").addEventListener("click", resetAll);
    document.getElementById("copyBtn").addEventListener("click", copyMedals);

    document.getElementById("includeIreland").addEventListener("change", (event) => {
      state.includeIreland = event.target.checked;
      if (!state.includeIreland) {
        const visible = visibleMeetings().map((m) => m.name);
        if (state.meeting !== "all" && !visible.includes(state.meeting)) state.meeting = "all";
      }
      renderMeetingChips();
      renderRaceList();
      renderMedalBoard();
      renderHeader();
      renderMedalStats();
    });

    document.getElementById("shortlistOnly").addEventListener("change", (event) => {
      state.shortlistOnly = event.target.checked;
      renderRaceList();
      renderMedalBoard();
    });

    let searchTimer = null;
    document.getElementById("searchInput").addEventListener("input", (event) => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.query = event.target.value;
        renderRaceList();
        renderMedalBoard();
      }, 90);
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && state.drawer) closeDrawer();
      if ((event.key === "Enter" || event.key === " ") && event.target.matches("tr[data-action='open-horse']")) {
        event.preventDefault();
        openDrawer(event.target.dataset.race, event.target.dataset.horse);
      }
    });
  }

  // ---------------------------------------------------------------------------
  // install / offline app
  // ---------------------------------------------------------------------------
  function initPwa() {
    const banner = document.getElementById("installBanner");
    const text = document.getElementById("installText");
    const installBtn = document.getElementById("installBtn");
    const dismissBtn = document.getElementById("installDismiss");
    if (!banner || !text || !installBtn || !dismissBtn) return;

    const isHttp = /^https?:$/.test(window.location.protocol);
    const isStandalone = window.matchMedia("(display-mode: standalone)").matches
      || window.navigator.standalone === true;
    let deferredPrompt = null;
    let dismissed = false;
    try {
      dismissed = localStorage.getItem("framed:install-dismissed") === "1";
    } catch (err) {
      /* localStorage can be unavailable under file:// */
    }

    function hideBanner() {
      banner.hidden = true;
    }

    function rememberDismissal() {
      dismissed = true;
      try {
        localStorage.setItem("framed:install-dismissed", "1");
      } catch (err) {
        /* ignore */
      }
    }

    function showBanner(message, showInstallButton) {
      if (dismissed || isStandalone) return;
      text.innerHTML = message;
      installBtn.hidden = !showInstallButton;
      banner.hidden = false;
    }

    dismissBtn.addEventListener("click", () => {
      hideBanner();
      rememberDismissal();
    });

    installBtn.addEventListener("click", async () => {
      if (!deferredPrompt) return;
      const prompt = deferredPrompt;
      deferredPrompt = null;
      prompt.prompt();
      try {
        const choice = await prompt.userChoice;
        if (choice.outcome === "accepted") {
          showToast("Installing Framed…");
        } else {
          rememberDismissal();
        }
      } catch (err) {
        /* the browser can reject a stale prompt */
      }
      hideBanner();
    });

    window.addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      deferredPrompt = event;
      showBanner(
        "Install <strong>Framed</strong> for one-tap access and offline use.",
        true
      );
    });

    window.addEventListener("appinstalled", () => {
      hideBanner();
      rememberDismissal();
      showToast("Framed is installed.");
    });

    if (isHttp && !isStandalone && !dismissed && /iphone|ipad|ipod/i.test(window.navigator.userAgent)) {
      showBanner(
        "Install <strong>Framed</strong>: tap <strong>Share</strong>, then <strong>Add to Home Screen</strong>.",
        false
      );
    }

    if ("serviceWorker" in navigator && isHttp) {
      window.addEventListener("load", () => {
        navigator.serviceWorker.register("sw.js").catch(() => {
          /* offline support is a bonus; the app still works online */
        });
      });
    }
  }

  // ---------------------------------------------------------------------------
  // boot
  // ---------------------------------------------------------------------------
  function init() {
    loadState();
    bindEvents();
    initPwa();
    renderHeader();
    renderMeetingChips();
    renderRaceList();
    renderMedalBoard();
    renderMedalStats();
    renderMethod();
    clockTimer = setInterval(() => {
      renderHeader();
      if (state.tab === "medals") renderMedalStats();
    }, 30000);
    window.addEventListener("beforeunload", () => clearInterval(clockTimer));
  }

  init();
})();
