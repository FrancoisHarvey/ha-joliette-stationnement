"""Tests de l'interprétation de la carte (sans Home Assistant)."""

import copy
from datetime import date, datetime, timedelta
import importlib.util
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"

# Chargé par chemin pour ne pas importer __init__.py, qui dépend de Home Assistant.
_spec = importlib.util.spec_from_file_location(
    "joliette_parser", ROOT / "custom_components/joliette_stationnement/parser.py"
)
p = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = p
_spec.loader.exec_module(p)

TZ = ZoneInfo("America/Toronto")
ITEM = json.loads((FIXTURES / "item_reel_2026-12-28.json").read_text("utf-8"))
WEBMAP = json.loads((FIXTURES / "webmap_reel_2026-12-28.json").read_text("utf-8"))
SOIR = datetime(2026, 12, 28, 23, 17, tzinfo=TZ)


def construit(**zones):
    """Carte CONSTRUITE (non observée) : visibilité (interdit, autorisé) par zone."""
    webmap = copy.deepcopy(WEBMAP)
    for layer in webmap["operationalLayers"]:
        for zone, (forbidden, permitted) in zones.items():
            if layer["title"] == f"Zone {zone} - Interdit":
                layer["visibility"] = forbidden
            elif layer["title"] == f"Zone {zone} - Autorisé":
                layer["visibility"] = permitted
    return webmap


def item(*args):
    return {"modified": int(datetime(*args, tzinfo=TZ).timestamp() * 1000)}


TOUT_PERMIS = construit(A=(False, True), B=(False, True), C=(False, True))


def etats(result):
    return {zone: (s.allowed, s.reason) for zone, s in result.items()}


def test_capture_reelle_interdit():
    result = p.parse(ITEM, WEBMAP, SOIR)
    assert etats(result) == dict.fromkeys("ABC", (False, "ok"))
    assert result["A"].morning == date(2026, 12, 29)
    assert result["A"].updated.strftime("%Y-%m-%d %H:%M") == "2026-12-28 13:31"


def test_permis_par_zone_construit():
    result = p.parse(ITEM, construit(B=(False, True)), SOIR)
    assert etats(result) == {"A": (False, "ok"), "B": (True, "ok"), "C": (False, "ok")}


@pytest.mark.parametrize(
    "visibility", [(True, True), (False, False), (None, True), (False, "true"), (0, 1.5)]
)
def test_visibilite_ambigue(visibility):
    result = p.parse(ITEM, construit(A=visibility), SOIR)
    assert etats(result)["A"] == (None, "non_reconnu")
    assert etats(result)["B"] == (False, "ok")


@pytest.mark.parametrize(
    ("now", "allowed", "reason"),
    [
        ((2026, 12, 28, 18, 0), True, "ok"),
        ((2026, 12, 29, 0, 0), True, "ok"),
        ((2026, 12, 29, 6, 59), True, "ok"),
        # La levée ne vaut que pour une nuit.
        ((2026, 12, 29, 7, 0), None, "en_attente"),
        ((2026, 12, 29, 16, 59), None, "en_attente"),
        ((2026, 12, 29, 17, 0), None, "perime"),
        ((2026, 12, 30, 2, 0), None, "perime"),
    ],
)
def test_expiration(now, allowed, reason):
    result = p.parse(ITEM, TOUT_PERMIS, datetime(*now, tzinfo=TZ))
    assert etats(result)["C"] == (allowed, reason)


@pytest.mark.parametrize(
    "now",
    [
        (2026, 12, 29, 7, 0),
        (2026, 12, 29, 16, 39),  # constaté en direct : carte inchangée depuis la veille
        (2026, 12, 29, 18, 0),
        (2026, 12, 30, 2, 0),
    ],
)
def test_interdit_non_mis_a_jour_reste_interdit(now):
    result = p.parse(ITEM, WEBMAP, datetime(*now, tzinfo=TZ))
    assert etats(result) == dict.fromkeys("ABC", (False, "interdit_par_defaut"))


def test_carte_perimee_zones_mixtes_construit():
    webmap = construit(A=(False, True), B=(True, True))
    result = p.parse(ITEM, webmap, datetime(2026, 12, 29, 18, 0, tzinfo=TZ))
    assert etats(result) == {
        "A": (None, "perime"),
        "B": (None, "non_reconnu"),
        "C": (False, "interdit_par_defaut"),
    }


def test_date_dans_le_futur():
    result = p.parse(item(2026, 12, 29, 5, 0), TOUT_PERMIS, SOIR)
    assert etats(result)["A"] == (None, "non_reconnu")


@pytest.mark.parametrize(
    ("now", "season"),
    [
        ((2026, 11, 14, 18, 0), True),  # nuit du 14 au 15 novembre
        ((2026, 11, 13, 18, 0), False),
        ((2027, 4, 14, 18, 0), True),  # nuit du 14 au 15 avril
        ((2027, 4, 15, 18, 0), False),
    ],
)
def test_saison(now, season):
    result = p.parse(item(*now), TOUT_PERMIS, datetime(*now, tzinfo=TZ))
    assert etats(result)["A"] == ((True, "ok") if season else (None, "hors_saison"))


def _sans(title):
    webmap = copy.deepcopy(TOUT_PERMIS)
    webmap["operationalLayers"] = [
        x for x in webmap["operationalLayers"] if x["title"] != title
    ]
    return webmap


def test_couche_manquante():
    result = p.parse(ITEM, _sans("Zone A - Interdit"), SOIR)
    assert etats(result)["A"] == (None, "non_reconnu")


def _avec(title):
    webmap = copy.deepcopy(TOUT_PERMIS)
    webmap["operationalLayers"].append({"title": title, "visibility": True})
    return webmap


@pytest.mark.parametrize(
    "webmap",
    [
        None,
        [],
        {},
        {"error": {"code": 400}},
        {"operationalLayers": []},
        {"operationalLayers": [{"visibility": True}]},
        _avec("Zone D - Interdit"),
        _avec("Zone A - Autorisé"),
    ],
)
def test_carte_non_reconnue(webmap):
    with pytest.raises(p.ParseError):
        p.parse(ITEM, webmap, SOIR)


@pytest.mark.parametrize(
    "bad", [None, {}, {"error": {}}, {"modified": "hier"}, {"modified": 10**30}]
)
def test_date_invalide(bad):
    with pytest.raises(p.ParseError):
        p.parse(bad, TOUT_PERMIS, SOIR)


def test_jamais_permis_sans_mise_a_jour_du_jour():
    """Balaye trois jours : « permis » seulement la nuit suivant la mise à jour."""
    start = datetime(2026, 12, 28, 13, 32, tzinfo=TZ)
    for minutes in range(0, 3 * 24 * 60, 7):
        now = start + timedelta(minutes=minutes)
        allowed = p.parse(ITEM, TOUT_PERMIS, now)["A"].allowed
        assert allowed is (True if now < datetime(2026, 12, 29, 7, tzinfo=TZ) else None)
