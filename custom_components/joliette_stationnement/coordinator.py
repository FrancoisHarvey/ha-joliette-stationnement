"""Récupération périodique de la carte de la Ville."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

from aiohttp import ClientError, ClientTimeout

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import DOMAIN, ITEM_URL
from .parser import (
    END_OF_NIGHT,
    STALE,
    TIMEZONE,
    UNRECOGNIZED,
    ParseError,
    ZoneStatus,
    parse,
)

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(minutes=15)

type JolietteConfigEntry = ConfigEntry[JolietteCoordinator]


def next_interval(now: datetime) -> timedelta:
    """15 min, ou moins pour rafraîchir à 7 h, quand l'état de la nuit expire."""
    end = datetime.combine(now.date(), END_OF_NIGHT, now.tzinfo)
    if now < end:
        # +5 s : le coordinateur peut se déclencher jusqu'à une seconde trop tôt.
        return min(SCAN_INTERVAL, end - now + timedelta(seconds=5))
    return SCAN_INTERVAL


class JolietteCoordinator(DataUpdateCoordinator[dict[str, ZoneStatus]]):
    """Interroge la carte et en tire l'état de chaque zone."""

    config_entry: JolietteConfigEntry

    def __init__(self, hass: HomeAssistant, entry: JolietteConfigEntry) -> None:
        """Initialise le coordinateur."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self._problems: dict[str, str] = {}

    async def _get_json(self, url: str) -> Any:
        session = async_get_clientsession(self.hass)
        async with session.get(
            url, params={"f": "json"}, timeout=ClientTimeout(total=30)
        ) as response:
            response.raise_for_status()
            return await response.json()

    async def _async_update_data(self) -> dict[str, ZoneStatus]:
        tz = await dt_util.async_get_time_zone(TIMEZONE)
        if tz is None:
            raise UpdateFailed(f"Fuseau horaire {TIMEZONE} introuvable")
        self.update_interval = next_interval(dt_util.now(tz))

        try:
            # L'ordre compte : la date d'abord. Si la Ville modifie la carte entre les
            # deux requêtes, on obtient une date trop vieille (inconnu), jamais un
            # vieil « autorisé » accompagné d'une date récente.
            item = await self._get_json(ITEM_URL)
            webmap = await self._get_json(f"{ITEM_URL}/data")
            data = parse(item, webmap, dt_util.now(tz))
        except (ClientError, TimeoutError) as err:
            raise UpdateFailed(f"Carte de la Ville inaccessible : {err!r}") from err
        except ParseError as err:
            raise UpdateFailed(f"Carte de la Ville non reconnue : {err}") from err
        except ValueError as err:
            raise UpdateFailed(f"Réponse JSON invalide : {err}") from err

        problems = {
            zone: status.reason
            for zone, status in data.items()
            if status.reason in (STALE, UNRECOGNIZED)
        }
        if problems and problems != self._problems:
            _LOGGER.warning(
                "État du stationnement inconnu (%s), carte mise à jour le %s",
                ", ".join(f"zone {z} : {r}" for z, r in problems.items()),
                data["A"].updated,
            )
        self._problems = problems
        return data
