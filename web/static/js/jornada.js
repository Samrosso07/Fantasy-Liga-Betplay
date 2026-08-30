(function () {
  const F = window.FANTASY;

  async function loadJornada(j) {
    const el = document.getElementById("jornada-content");
    el.innerHTML = `<div class="card"><p class="empty-state">Cargando...</p></div>`;
    try {
      const data = await apiFetch(`/api/jornada/${j}`);
      render(data);
    } catch (e) {
      el.innerHTML = `<div class="card"><div class="alert alert-error">${escapeHtml(e.message)}</div></div>`;
    }
  }

  function render(data) {
    const el = document.getElementById("jornada-content");
    const rows = data.detalle_jugadores
      .map((p) => {
        const tag = p.is_captain ? '<span class="badge badge-cap">C</span>' : p.is_vice_captain ? '<span class="badge badge-vice">V</span>' : "";
        const doubledNote = p.doubled ? ` <span style="color:var(--good)">(x2)</span>` : "";
        return `
          <tr>
            <td><span class="pos-pill pos-${p.position_group}">${p.position_group}</span></td>
            <td>
              <span class="player-identity">
                ${flagImgHtml(p)}
                ${teamCrestHtml(p)}
                <span>${escapeHtml(p.name)}</span> ${tag}
              </span>
            </td>
            <td class="num">${p.minutes}'</td>
            <td class="num">${p.points}${doubledNote}</td>
          </tr>`;
      })
      .join("");

    el.innerHTML = `
      <div class="card">
        <div class="stats-row">
          <div class="stat"><span class="value">${data.puntos_totales}</span><span class="label">Puntos totales</span></div>
          <div class="stat"><span class="value">${data.puntos_titulares}</span><span class="label">Titulares</span></div>
          <div class="stat"><span class="value">+${data.bono_capitan}</span><span class="label">Bono capitán</span></div>
          <div class="stat"><span class="value">-${data.costo_transferencias}</span><span class="label">Transferencias</span></div>
        </div>
      </div>
      <div class="card">
        <table>
          <thead><tr><th>Pos</th><th>Jugador</th><th class="num">Minutos</th><th class="num">Puntos</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
  }

  document.addEventListener("DOMContentLoaded", () => {
    const tabs = document.getElementById("jornada-tabs");
    if (tabs) {
      tabs.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-jornada]");
        if (!btn) return;
        tabs.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
        const j = Number(btn.dataset.jornada);
        history.replaceState(null, "", `?j=${j}`);
        loadJornada(j);
      });
    }
    if (F.jornadaInicial) loadJornada(F.jornadaInicial);
  });
})();
