(function () {
  async function openJornada(jornada, force) {
    try {
      await apiFetch("/api/admin/jornada/open", {
        method: "POST",
        body: JSON.stringify({ jornada, force: !!force }),
      });
      location.reload();
    } catch (e) {
      showAlert("admin-alert", e.message, "error");
    }
  }

  async function lockJornada(jornada) {
    if (!confirm(`¿Cerrar la jornada ${jornada}? Esto calcula y congela el puntaje de todos los equipos.`)) return;
    try {
      const res = await apiFetch("/api/admin/jornada/lock", {
        method: "POST",
        body: JSON.stringify({ jornada }),
      });
      if (res.avisos && res.avisos.length) {
        showAlert("admin-alert", `Jornada cerrada. Avisos: ${res.avisos.join(" | ")}`, "error");
      } else {
        showAlert("admin-alert", `Jornada cerrada. ${res.equipos_calculados} equipo(s) calculados.`, "ok");
      }
      setTimeout(() => location.reload(), 1200);
    } catch (e) {
      showAlert("admin-alert", e.message, "error");
    }
  }

  async function syncNow() {
    const btn = document.getElementById("btn-sync");
    btn.disabled = true;
    btn.textContent = "Sincronizando...";
    try {
      const res = await apiFetch("/api/admin/sync", { method: "POST" });
      showAlert(
        "sync-alert",
        `${res.jugadores_actualizados} jugadores, ${res.partidos_procesados} partidos nuevos, ` +
          `${res.precios_generados} precios recalculados.` +
          (res.avisos_jornada.length ? ` Avisos: ${res.avisos_jornada.join(" | ")}` : ""),
        "ok"
      );
      setTimeout(() => location.reload(), 1500);
    } catch (e) {
      showAlert("sync-alert", e.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Sincronizar ahora";
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const syncBtn = document.getElementById("btn-sync");
    if (syncBtn) syncBtn.addEventListener("click", syncNow);

    const rows = document.getElementById("admin-rows");
    if (!rows) return;
    rows.addEventListener("click", (e) => {
      const openBtn = e.target.closest("[data-open]");
      if (openBtn) return openJornada(Number(openBtn.dataset.open), openBtn.dataset.force);
      const lockBtn = e.target.closest("[data-lock]");
      if (lockBtn) return lockJornada(Number(lockBtn.dataset.lock));
    });
  });
})();
