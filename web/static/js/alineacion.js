(function () {
  const F = window.FANTASY;
  if (!F.jornada) return;

  const LIMITS = { POR: [1, 1], DEF: [3, 5], MED: [2, 5], DEL: [1, 3] };
  const starters = new Set();
  let captainId = null;
  let viceId = null;

  function byId(list) {
    const map = {};
    list.forEach((p) => (map[p.player_id] = p));
    return map;
  }
  const squadById = byId(F.squad);

  function counts() {
    const c = { POR: 0, DEF: 0, MED: 0, DEL: 0 };
    starters.forEach((id) => {
      const p = squadById[id];
      if (p) c[p.position_group]++;
    });
    return c;
  }

  function renderBoard() {
    const el = document.getElementById("squad-board");
    const order = { POR: 0, DEF: 1, MED: 2, DEL: 3 };
    const sorted = [...F.squad].sort(
      (a, b) => order[a.position_group] - order[b.position_group] || b.price_paid - a.price_paid
    );

    const sections = { POR: [], DEF: [], MED: [], DEL: [] };
    sorted.forEach((p) => sections[p.position_group].push(p));

    let html = "";
    Object.keys(sections).forEach((pos) => {
      html += `<div class="section-label">${pos}</div><div class="grid" style="grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));">`;
      sections[pos].forEach((p) => {
        const isStarter = starters.has(p.player_id);
        const isCap = captainId === p.player_id;
        const isVice = viceId === p.player_id;
        html += `
          <div class="pitch-slot ${isStarter ? "selected" : ""}" data-toggle="${p.player_id}">
            <span class="player-identity">
              ${flagImgHtml(p)}
              ${teamCrestHtml(p)}
              <span class="name">${escapeHtml(p.name)}</span>
              ${isCap ? '<span class="badge badge-cap">C</span>' : ""}
              ${isVice ? '<span class="badge badge-vice">V</span>' : ""}
            </span>
            ${
              isStarter
                ? `<span>
                     <button class="btn btn-sm btn-ghost" data-cap="${p.player_id}" title="Capitán">C</button>
                     <button class="btn btn-sm btn-ghost" data-vice="${p.player_id}" title="Vice-capitán">V</button>
                   </span>`
                : ""
            }
          </div>`;
      });
      html += `</div>`;
    });
    el.innerHTML = html;

    el.querySelectorAll("[data-toggle]").forEach((slot) => {
      slot.addEventListener("click", (e) => {
        if (e.target.closest("[data-cap],[data-vice]")) return;
        const id = Number(slot.dataset.toggle);
        toggleStarter(id);
      });
    });
    el.querySelectorAll("[data-cap]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const id = Number(btn.dataset.cap);
        captainId = id;
        if (viceId === id) viceId = null;
        renderBoard();
        updateStats();
      });
    });
    el.querySelectorAll("[data-vice]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const id = Number(btn.dataset.vice);
        viceId = id;
        if (captainId === id) captainId = null;
        renderBoard();
        updateStats();
      });
    });
  }

  function toggleStarter(id) {
    const p = squadById[id];
    if (starters.has(id)) {
      starters.delete(id);
      if (captainId === id) captainId = null;
      if (viceId === id) viceId = null;
    } else {
      const [, max] = LIMITS[p.position_group];
      if (starters.size >= 11) return;
      if (counts()[p.position_group] >= max) return;
      starters.add(id);
    }
    renderBoard();
    updateStats();
  }

  function updateStats() {
    document.getElementById("stat-titulares").textContent = `${starters.size}/11`;
    document.getElementById("stat-cap").textContent = captainId ? squadById[captainId].name : "—";
    document.getElementById("stat-vice").textContent = viceId ? squadById[viceId].name : "—";

    const c = counts();
    const el = document.getElementById("formation-check");
    el.innerHTML = Object.keys(LIMITS)
      .map((pos) => {
        const [min, max] = LIMITS[pos];
        const ok = c[pos] >= min && c[pos] <= max;
        return `<span class="formation-item ${ok ? "ok" : "bad"}">${pos} ${c[pos]} (${min}-${max})</span>`;
      })
      .join("");

    const formationOk = Object.keys(LIMITS).every((pos) => {
      const [min, max] = LIMITS[pos];
      return c[pos] >= min && c[pos] <= max;
    });
    const complete = starters.size === 11 && formationOk && captainId && viceId && captainId !== viceId;
    document.getElementById("btn-save-lineup").disabled = !complete;
  }

  async function loadExisting() {
    const data = await apiFetch(`/api/lineup?jornada=${F.jornada}`);
    (data.lineup || []).forEach((row) => {
      starters.add(row.player_id);
      if (row.is_captain) captainId = row.player_id;
      if (row.is_vice_captain) viceId = row.player_id;
    });
    renderBoard();
    updateStats();
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("btn-save-lineup").addEventListener("click", async () => {
      const picks = [...starters].map((id) => ({
        player_id: id,
        is_captain: id === captainId,
        is_vice_captain: id === viceId,
      }));
      try {
        await apiFetch("/api/lineup", {
          method: "POST",
          body: JSON.stringify({ jornada: F.jornada, picks }),
        });
        showAlert("lineup-alert", "Alineación guardada.", "ok");
      } catch (e) {
        showAlert("lineup-alert", e.message, "error");
      }
    });
    loadExisting();
  });
})();
