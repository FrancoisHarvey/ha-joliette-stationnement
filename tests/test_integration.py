"""Tests dans Home Assistant (requiert pytest-homeassistant-custom-component)."""

import json
from pathlib import Path

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.joliette_stationnement.const import DOMAIN, ITEM_URL

FIXTURES = Path(__file__).parent / "fixtures"
ITEM = json.loads((FIXTURES / "item_reel_2026-12-28.json").read_text("utf-8"))
WEBMAP = json.loads((FIXTURES / "webmap_reel_2026-12-28.json").read_text("utf-8"))
SENSOR = "binary_sensor.joliette_stationnement_permis_zone_{}"


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Active custom_components/."""


@pytest.fixture
def city(aioclient_mock):
    """Simule la carte de la Ville."""

    def reply(webmap=WEBMAP, **kwargs):
        aioclient_mock.clear_requests()
        aioclient_mock.get(f"{ITEM_URL}?f=json", json=ITEM, **kwargs)
        aioclient_mock.get(f"{ITEM_URL}/data?f=json", json=webmap, **kwargs)

    reply()
    return reply


async def _add(hass):
    hass.config.language = "fr"
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return result["result"]


async def _tick(hass, freezer, moment):
    freezer.move_to(moment)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_flow_states_and_unload(hass, city, freezer):
    freezer.move_to("2026-12-28 18:00:00-05:00")
    entry = await _add(hass)
    for zone in "abc":
        assert hass.states.get(SENSOR.format(zone)).state == "off"
    attrs = hass.states.get(SENSOR.format("b")).attributes
    assert attrs["raison"] == "ok"
    assert (attrs["nuit_du"], attrs["nuit_au"]) == ("2026-12-28", "2026-12-29")
    assert "device_class" not in attrs

    # Instance unique.
    again = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert again["type"] is FlowResultType.ABORT
    assert again["reason"] == "single_instance_allowed"

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


def _zone_b_permise():
    """Carte CONSTRUITE : zone B « Autorisé », les autres « Interdit »."""
    webmap = json.loads(json.dumps(WEBMAP))
    for layer in webmap["operationalLayers"]:
        if layer["title"].startswith("Zone B"):
            layer["visibility"] = not layer["visibility"]
    return webmap


async def test_allowed_then_expires_at_seven(hass, city, freezer):
    """« Permis » disparaît à 7 h, sans attendre 15 minutes."""
    city(_zone_b_permise())
    freezer.move_to("2026-12-29 06:55:00-05:00")
    await _add(hass)
    assert hass.states.get(SENSOR.format("a")).state == "off"
    assert hass.states.get(SENSOR.format("b")).state == "on"

    await _tick(hass, freezer, "2026-12-29 07:00:10-05:00")
    state = hass.states.get(SENSOR.format("b"))
    assert (state.state, state.attributes["raison"]) == ("unknown", "en_attente")
    state = hass.states.get(SENSOR.format("a"))
    assert (state.state, state.attributes["raison"]) == ("off", "interdit_par_defaut")


async def test_stale_is_logged(hass, city, freezer, caplog):
    city(_zone_b_permise())
    freezer.move_to("2026-12-29 18:00:00-05:00")
    await _add(hass)
    assert hass.states.get(SENSOR.format("a")).state == "off"
    assert hass.states.get(SENSOR.format("b")).state == "unknown"
    assert "zone B : perime" in caplog.text
    assert "zone A" not in caplog.text


@pytest.mark.parametrize(
    "failure", [{"status": 500}, {"exc": TimeoutError()}, {"webmap": {"error": {}}}]
)
async def test_failure_gives_unavailable(hass, city, freezer, failure):
    freezer.move_to("2026-12-28 18:00:00-05:00")
    await _add(hass)
    city(**failure)
    await _tick(hass, freezer, "2026-12-28 18:16:00-05:00")
    assert hass.states.get(SENSOR.format("a")).state == "unavailable"

    city()
    await _tick(hass, freezer, "2026-12-28 18:32:00-05:00")
    assert hass.states.get(SENSOR.format("a")).state == "off"


async def test_initial_failure_retries(hass, city, freezer):
    city(status=500)
    entry = await _add(hass)
    assert entry.state is ConfigEntryState.SETUP_RETRY
