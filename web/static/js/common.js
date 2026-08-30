async function apiFetch(url, opts) {
  opts = opts || {};
  opts.headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
  const res = await fetch(url, opts);
  const data = await res.json();
  if (!res.ok) {
    const err = new Error(data.error || "Error desconocido");
    err.data = data;
    throw err;
  }
  return data;
}

function showAlert(containerId, message, type) {
  const el = document.getElementById(containerId);
  if (!el) return;
  el.innerHTML = `<div class="alert alert-${type || "error"}">${escapeHtml(message)}</div>`;
}

function clearAlert(containerId) {
  const el = document.getElementById(containerId);
  if (el) el.innerHTML = "";
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

// Bandera de país del jugador (viene de ESPN, ver transform.parse_roster) y
// un círculo partido a la mitad con los dos colores del equipo real (ver
// config.TEAM_COLORS) — se reutiliza en equipo.js, alineacion.js y jornada.js.
function flagImgHtml(p) {
  if (!p.flag_url) return "";
  return `<img class="flag-icon" src="${p.flag_url}" alt="${escapeHtml(p.nationality || "")}" title="${escapeHtml(p.nationality || "")}" loading="lazy">`;
}

function teamDotStyle(p) {
  const c1 = p.color_primary || "#3a4666";
  const c2 = p.color_secondary || "#3a4666";
  return `--c1:${c1};--c2:${c2}`;
}

// Escudo del equipo real; si no hay URL o la imagen falla al cargar, cae
// al círculo de dos colores (ver .team-dot / teamDotStyle arriba).
function teamCrestHtml(p) {
  const teamName = p.real_team || p.real_team_name || "";
  const dot = `<span class="team-dot" style="${teamDotStyle(p)}" title="${escapeHtml(teamName)}"></span>`;
  if (!p.logo_url) return dot;
  const style = teamDotStyle(p).replace(/"/g, "&quot;");
  return `<img class="team-crest" src="${p.logo_url}" alt="${escapeHtml(teamName)}" title="${escapeHtml(teamName)}" loading="lazy" onerror="this.outerHTML='<span class=&quot;team-dot&quot; style=&quot;${style}&quot; title=&quot;${escapeHtml(teamName)}&quot;></span>'">`;
}
