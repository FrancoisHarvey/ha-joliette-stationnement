"""Interprétation de la carte de stationnement hivernal (sans dépendance à HA).

La Ville affiche, pour chaque zone, soit la couche « Zone X - Interdit », soit la
couche « Zone X - Autorisé ». L'état est donc la visibilité de ces couches.

Règlement 198-2024 : du 15 novembre au 15 avril, le stationnement est interdit de
minuit à 7 h sauf si un avis de levée est publié, au plus tard à 17 h la veille. Un
avis ne vaut que pour UNE nuit. Si la carte n'a pas été mise à jour pour cette nuit :
- « Interdit » reste vrai, car l'interdiction s'applique par défaut ;
- « Autorisé » ne prouve rien, car la levée affichée visait une nuit précédente.

En cas de doute, le résultat est None (inconnu), jamais True.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
import unicodedata

TIMEZONE = "America/Toronto"
ZONES = ("A", "B", "C")
END_OF_NIGHT = time(7)
PUBLICATION_DEADLINE = time(17)

OK = "ok"
DEFAULT_BAN = "interdit_par_defaut"  # aucune levée publiée pour cette nuit
PENDING = "en_attente"  # « Autorisé » d'une nuit précédente, avant 17 h
STALE = "perime"  # « Autorisé » d'une nuit précédente, après 17 h
UNRECOGNIZED = "non_reconnu"
OFF_SEASON = "hors_saison"


class ParseError(ValueError):
    """La réponse n'a pas la forme attendue."""


@dataclass(frozen=True)
class ZoneStatus:
    """État d'une zone pour une nuit (de minuit à 7 h, le matin de `morning`)."""

    allowed: bool | None
    reason: str
    morning: date
    updated: datetime


def night_morning(now: datetime) -> date:
    """Date du matin de la nuit en cours (avant 7 h) ou de la prochaine nuit."""
    return now.date() if now.time() < END_OF_NIGHT else now.date() + timedelta(days=1)


def in_season(morning: date) -> bool:
    """Vrai du 15 novembre au 15 avril inclusivement."""
    return (morning.month, morning.day) >= (11, 15) or (
        morning.month,
        morning.day,
    ) <= (4, 15)


def _normalize(title: str) -> str:
    return " ".join(unicodedata.normalize("NFC", title).casefold().split())


def _zone_layers(webmap: Any) -> dict[str, Any]:
    """Retourne {titre: visibilité} des couches de zones, ou lève ParseError."""
    layers = webmap.get("operationalLayers") if isinstance(webmap, dict) else None
    if not isinstance(layers, list):
        raise ParseError("operationalLayers absent")

    known = {f"zone {z.lower()} - {s}" for z in ZONES for s in ("interdit", "autorisé")}
    found: dict[str, Any] = {}
    for layer in layers:
        if not isinstance(layer, dict) or not isinstance(layer.get("title"), str):
            raise ParseError("couche sans titre")
        title = _normalize(layer["title"])
        if not title.startswith("zone"):
            continue
        # Une zone ajoutée ou renommée change le sens des autres : on refuse tout.
        if title not in known or title in found:
            raise ParseError(f"couche inattendue : {layer['title']!r}")
        found[title] = layer.get("visibility")
    if not found:
        raise ParseError("aucune couche de zone")
    return found


def _modified(item: Any) -> datetime:
    value = item.get("modified") if isinstance(item, dict) else None
    if not isinstance(value, int) or isinstance(value, bool):
        raise ParseError("date de modification absente")
    try:
        return datetime.fromtimestamp(value / 1000, UTC)
    except (OverflowError, OSError, ValueError) as err:
        raise ParseError("date de modification invalide") from err


def parse(item: Any, webmap: Any, now: datetime) -> dict[str, ZoneStatus]:
    """Calcule l'état de chaque zone. `now` doit être à l'heure de Joliette."""
    updated = _modified(item).astimezone(now.tzinfo)
    layers = _zone_layers(webmap)
    morning = night_morning(now)
    # Une mise à jour concerne cette nuit si elle suit la fin de la nuit précédente.
    window_start = datetime.combine(
        morning - timedelta(days=1), END_OF_NIGHT, now.tzinfo
    )

    result: dict[str, ZoneStatus] = {}
    for zone in ZONES:
        forbidden = layers.get(f"zone {zone.lower()} - interdit")
        permitted = layers.get(f"zone {zone.lower()} - autorisé")
        allowed: bool | None = None
        if not in_season(morning):
            reason = OFF_SEASON
        elif updated > now + timedelta(minutes=10):
            reason = UNRECOGNIZED  # date dans le futur
        elif (forbidden, permitted) == (True, False):
            allowed = False
            reason = OK if updated >= window_start else DEFAULT_BAN
        elif (forbidden, permitted) != (False, True):
            reason = UNRECOGNIZED
        elif updated >= window_start:
            allowed, reason = True, OK
        else:
            before_deadline = END_OF_NIGHT <= now.time() < PUBLICATION_DEADLINE
            reason = PENDING if before_deadline else STALE
        result[zone] = ZoneStatus(allowed, reason, morning, updated)
    return result
