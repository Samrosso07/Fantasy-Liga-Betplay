(function () {
  const F = window.FANTASY;

  async function loadLeagues() {
    const el = document.getElementById("leagues-container");
    const mis_ligas = await apiFetch("/api/leagues");
    if (mis_ligas.length === 0) {
      el.innerHTML = `<div class="card"><p class="empty-state">Todavía no estás en ninguna liga.</p></div>`;
      return;
    }
    el.innerHTML = mis_ligas
      .map((lg) => {
        const rows = lg.standings
          .map(
            (r) => `
            <tr class="${r.team_id === F.teamId ? "me" : ""}">
              <td>${r.posicion}</td>
              <td>${escapeHtml(r.equipo)}</td>
              <td>${escapeHtml(r.usuario)}</td>
              <td class="num">${r.puntos_totales}</td>
            </tr>`
          )
          .join("");
        return `
          <div class="card">
            <div class="card-header">
              <h2>${escapeHtml(lg.name)}</h2>
              <span class="code-display" style="font-size: 0.9rem; padding: 6px 12px;">${lg.invite_code}</span>
            </div>
            <table>
              <thead><tr><th>#</th><th>Equipo</th><th>Manager</th><th class="num">Puntos</th></tr></thead>
              <tbody>${rows}</tbody>
            </table>
          </div>`;
      })
      .join("");
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("btn-create-league").addEventListener("click", async () => {
      const name = document.getElementById("new-league-name").value.trim();
      if (!name) return showAlert("create-alert", "Ponle un nombre a la liga.", "error");
      try {
        await apiFetch("/api/league", { method: "POST", body: JSON.stringify({ name }) });
        document.getElementById("new-league-name").value = "";
        clearAlert("create-alert");
        loadLeagues();
      } catch (e) {
        showAlert("create-alert", e.message, "error");
      }
    });

    document.getElementById("btn-join-league").addEventListener("click", async () => {
      const code = document.getElementById("join-code").value.trim().toUpperCase();
      if (!code) return showAlert("join-alert", "Escribe un código.", "error");
      try {
        await apiFetch("/api/league/join", { method: "POST", body: JSON.stringify({ code }) });
        document.getElementById("join-code").value = "";
        clearAlert("join-alert");
        loadLeagues();
      } catch (e) {
        showAlert("join-alert", e.message, "error");
      }
    });

    loadLeagues();
  });
})();
