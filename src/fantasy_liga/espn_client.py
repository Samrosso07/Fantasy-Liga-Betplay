"""
Cliente delgado sobre la API interna (no documentada) de ESPN para la Liga
BetPlay. Ver reglas_puntaje.md y la investigación de la Fase 0 para el
contexto de por qué se eligió esta fuente y sus límites.

Detalle importante encontrado en la Fase 0: el host `site.api.espn.com`
devuelve 403 de forma consistente; `site.web.api.espn.com` sí responde. Este
cliente usa ese segundo host a propósito, no por descuido.
"""
import time

import requests

from . import config


class EspnClient:
    def __init__(self, league=config.LEAGUE_SLUG, session=None,
                 timeout=config.REQUEST_TIMEOUT_SECONDS,
                 delay=config.REQUEST_DELAY_SECONDS):
        self.league = league
        self.timeout = timeout
        self.delay = delay
        self.session = session or requests.Session()
        self.session.headers.update({
            "User-Agent": config.USER_AGENT,
            "Referer": "https://www.espn.com/",
            "Accept": "application/json",
        })

    def _base(self):
        return config.ESPN_BASE.format(league=self.league)

    def _get(self, path, params=None):
        url = f"{self._base()}{path}"
        resp = self.session.get(url, params=params, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        if self.delay:
            time.sleep(self.delay)
        return data

    def get_teams(self):
        """Lista los 20 equipos de la liga con su id interno de ESPN."""
        data = self._get("/teams")
        return data["sports"][0]["leagues"][0]["teams"]

    def get_roster(self, team_id):
        """Plantilla completa de un equipo (id, nombre, posición, dorsal)."""
        return self._get(f"/teams/{team_id}/roster")

    def get_scoreboard(self, date_from, date_to=None):
        """Partidos en un rango de fechas. Formato de fecha: YYYYMMDD."""
        dates = date_from if date_to is None else f"{date_from}-{date_to}"
        return self._get("/scoreboard", params={"dates": dates})

    def get_summary(self, event_id):
        """Resumen completo de un partido: alineaciones, stats por jugador,
        eventos clave (goles, tarjetas, cambios)."""
        return self._get("/summary", params={"event": event_id})
