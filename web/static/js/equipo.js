(function () {
  const F = window.FANTASY;
  let allPlayers = [];
  let posFilter = "ALL";
  let searchTerm = "";

  // --- estado propio del modo "armar equipo" (sin equipo todavía) -------
  const selected = new Set();

  // --- estado propio del modo "ya tengo equipo" (transferencias) --------
  let squadIds = new Set((F.squad || []).map((p) => p.player_id));
  let outgoingPlayer = null; // jugador marcado para vender

  function positionCount(ids, allById) {
    const counts = { POR: 0, DEF: 0, MED: 0, DEL: 0 };
    ids.forEach((id) => {
      const p = allById[id];
      if (p) counts[p.position_group] = (counts[p.position_group] || 0) + 1;
    });
    return counts;
  }

  function byId(list) {
    const map = {};
    list.forEach((p) => (map[p.player_id] = p));
    return map;
  }

  async function loadPlayers() {
    allPlayers = await apiFetch("/api/players");
    render();
  }

  function matchesFilters(p) {
    if (posFilter !== "ALL" && p.position_group !== posFilter) return false;
    if (!searchTerm) return true;
    const term = searchTerm.toLowerCase();
    return (
      p.name.toLowerCase().includes(term) ||
      (p.real_team || "").toLowerCase().includes(term)
    );
  }

  function playerRowHtml(p, actionHtml) {
    const teamName = p.real_team || p.real_team_name || "";
    return `
      <div class="player-row">
        <span class="pos-pill pos-${p.position_group}">${p.position_group}</span>
        <span class="player-identity">
          ${flagImgHtml(p)}
          ${teamCrestHtml(p)}
          <span>
            <div class="player-name">${escapeHtml(p.name)}</div>
            <div class="player-team">${escapeHtml(teamName)}</div>
          </span>
        </span>
        <span class="player-points">${p.points_used} pts</span>
        <span class="player-price">${p.price}</span>
        <span>${actionHtml}</span>
      </div>`;
  }

  function renderPlayerListBuilder() {
    const listEl = document.getElementById("player-list");
    const rows = allPlayers
      .filter((p) => !selected.has(p.player_id))
      .filter(matchesFilters)
      .slice(0, 200)
      .map((p) => {
        const disabled = selected.size >= 15 ? "disabled" : "";
        return playerRowHtml(
          p,
          `<button class="btn btn-sm" ${disabled} data-add="${p.player_id}">+ agregar</button>`
        );
      });
    listEl.innerHTML = rows.join("") || `<p class="empty-state">Sin resultados.</p>`;
    listEl.querySelectorAll("[data-add]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selected.add(Number(btn.dataset.add));
        render();
      });
    });
  }

  function renderMySquad() {
    const el = document.getElementById("my-squad-list");
    const allById = byId(allPlayers);
    if (selected.size === 0) {
      el.innerHTML = `<p class="empty-state">Todavía no has agregado jugadores.</p>`;
      return;
    }
    const order = { POR: 0, DEF: 1, MED: 2, DEL: 3 };
    const rows = [...selected]
      .map((id) => allById[id])
      .filter(Boolean)
      .sort((a, b) => order[a.position_group] - order[b.position_group] || b.price - a.price)
      .map((p) =>
        playerRowHtml(
          p,
          `<button class="btn btn-ghost btn-sm" data-remove="${p.player_id}">quitar</button>`
        )
      );
    el.innerHTML = rows.join("");
    el.querySelectorAll("[data-remove]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selected.delete(Number(btn.dataset.remove));
        render();
      });
    });
  }

  function renderSummaryBuilder() {
    const allById = byId(allPlayers);
    const spent = [...selected].reduce((sum, id) => sum + (allById[id]?.price || 0), 0);
    const counts = positionCount(selected, allById);
    const need = F.squadComposition;

    document.getElementById("stat-spent").textContent = spent;
    document.getElementById("stat-count").textContent = `${selected.size}/15`;
    const pct = Math.min(100, (spent / F.budget) * 100);
    const fill = document.getElementById("budget-fill");
    fill.style.width = pct + "%";
    fill.classList.toggle("over", spent > F.budget);

    const checkEl = document.getElementById("formation-check");
    checkEl.innerHTML = Object.keys(need)
      .map((pos) => {
        const ok = counts[pos] === need[pos];
        return `<span class="formation-item ${ok ? "ok" : "bad"}">${pos} ${counts[pos]}/${need[pos]}</span>`;
      })
      .join("");

    const realTeamCounts = {};
    selected.forEach((id) => {
      const rt = allById[id]?.real_team_id;
      realTeamCounts[rt] = (realTeamCounts[rt] || 0) + 1;
    });
    const overRealTeam = Object.values(realTeamCounts).some((n) => n > F.maxPerRealTeam);

    const complete = selected.size === 15 && Object.keys(need).every((pos) => counts[pos] === need[pos]);
    const overBudget = spent > F.budget;
    const nameFilled = document.getElementById("team-name").value.trim().length > 0;

    document.getElementById("btn-save-team").disabled = !complete || overBudget || overRealTeam || !nameFilled;

    if (overRealTeam) {
      showAlert("builder-alert", `Máximo ${F.maxPerRealTeam} jugadores del mismo equipo real.`, "error");
    } else {
      clearAlert("builder-alert");
    }
  }

  function render() {
    if (!F.hasTeam) {
      renderPlayerListBuilder();
      renderMySquad();
      renderSummaryBuilder();
    } else {
      renderPlayerListTransfer();
    }
  }

  // ---- modo "ya tengo equipo": transferencias -----------------------
  function renderSquadOwned() {
    const el = document.getElementById("squad-owned");
    const order = { POR: 0, DEF: 1, MED: 2, DEL: 3 };
    const rows = [...F.squad]
      .sort((a, b) => order[a.position_group] - order[b.position_group] || b.price_paid - a.price_paid)
      .map((p) =>
        playerRowHtml(
          { ...p, price: p.price_paid, points_used: "" },
          `<button class="btn btn-ghost btn-sm" data-sell="${p.player_id}">vender</button>`
        ).replace("pts</span>", "</span>")
      );
    el.innerHTML = rows.join("");
    el.querySelectorAll("[data-sell]").forEach((btn) => {
      btn.addEventListener("click", () => {
        outgoingPlayer = F.squad.find((p) => p.player_id === Number(btn.dataset.sell));
        document.getElementById("transfer-panel").style.display = "block";
        document.getElementById("transfer-panel").scrollIntoView({ behavior: "smooth" });
        renderPlayerListTransfer();
      });
    });
  }

  function renderPlayerListTransfer() {
    const listEl = document.getElementById("player-list");
    if (!listEl) return;
    if (!outgoingPlayer) {
      listEl.innerHTML = `<p class="empty-state">Elige primero a quién vender.</p>`;
      return;
    }
    const rows = allPlayers
      .filter((p) => p.position_group === outgoingPlayer.position_group)
      .filter((p) => !squadIds.has(p.player_id))
      .filter(matchesFilters)
      .slice(0, 200)
      .map((p) =>
        playerRowHtml(p, `<button class="btn btn-sm" data-buy="${p.player_id}">comprar</button>`)
      );
    listEl.innerHTML = rows.join("") || `<p class="empty-state">Sin resultados.</p>`;
    listEl.querySelectorAll("[data-buy]").forEach((btn) => {
      btn.addEventListener("click", () => doTransfer(Number(btn.dataset.buy)));
    });
  }

  async function doTransfer(playerInId) {
    try {
      const res = await apiFetch("/api/transfer", {
        method: "POST",
        body: JSON.stringify({ player_out_id: outgoingPlayer.player_id, player_in_id: playerInId }),
      });
      showAlert("transfer-alert", `Transferencia hecha (costo: ${res.cost} pts). Recargando...`, "ok");
      setTimeout(() => location.reload(), 900);
    } catch (e) {
      showAlert("transfer-alert", e.message, "error");
    }
  }

  // ---- eventos comunes -------------------------------------------------
  document.addEventListener("DOMContentLoaded", () => {
    const searchEl = document.getElementById("player-search");
    if (searchEl) {
      searchEl.addEventListener("input", (e) => {
        searchTerm = e.target.value;
        render();
      });
    }
    const tabsEl = document.getElementById("pos-tabs");
    if (tabsEl) {
      tabsEl.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-pos]");
        if (!btn) return;
        posFilter = btn.dataset.pos;
        tabsEl.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
        render();
      });
    }
    const nameEl = document.getElementById("team-name");
    if (nameEl) nameEl.addEventListener("input", renderSummaryBuilder);

    const saveBtn = document.getElementById("btn-save-team");
    if (saveBtn) {
      saveBtn.addEventListener("click", async () => {
        try {
          await apiFetch("/api/team", {
            method: "POST",
            body: JSON.stringify({
              name: document.getElementById("team-name").value.trim(),
              player_ids: [...selected],
            }),
          });
          location.reload();
        } catch (e) {
          showAlert("builder-alert", e.message, "error");
        }
      });
    }

    const cancelBtn = document.getElementById("btn-cancel-transfer");
    if (cancelBtn) {
      cancelBtn.addEventListener("click", () => {
        outgoingPlayer = null;
        document.getElementById("transfer-panel").style.display = "none";
      });
    }

    if (F.hasTeam) {
      renderSquadOwned();
    }
    loadPlayers();
  });
})();
