"""Self-reading submission: the staged number and the submit button.

All values are SYNTHETIC; only the HTTP client is stubbed. The stub's window is
20-31 Oct 2026 and the fixture's today is 25 Oct, so the window is open.
"""

from __future__ import annotations

from datetime import date, datetime
from unittest.mock import patch

import pytest

pytest.importorskip("homeassistant")

from aioengieromania import EngieAlreadyReadError  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402

from custom_components.engie_romania.const import DOMAIN  # noqa: E402

from . import payloads as P  # noqa: E402
from .stub import StubApi  # noqa: E402
from .test_integration_setup import _reset_stub, entry, loaded  # noqa: E402,F401

NUMBER = f"number.{DOMAIN}_{P.POC_A}_gas_reading_to_submit"
BUTTON = f"button.{DOMAIN}_{P.POC_A}_submit_gas_reading"


async def _stage_and_press(hass: HomeAssistant, value: float) -> None:
    await hass.services.async_call(
        "number", "set_value", {"entity_id": NUMBER, "value": value}, blocking=True
    )
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)


async def test_the_number_starts_at_the_last_index(hass: HomeAssistant, loaded):
    state = hass.states.get(NUMBER)
    assert state.state == "1234.0"
    assert state.attributes["unit_of_measurement"] == "m³"
    assert hass.states.get(BUTTON).attributes["will_submit_to_engie"] is True


async def test_a_press_in_the_window_sends_once(hass: HomeAssistant, loaded):
    await _stage_and_press(hass, 1300)
    assert [(s[2], s[3], s[5]) for s in StubApi.submitted] == [("gaz", "555", 1300)]

    attrs = hass.states.get(BUTTON).attributes
    assert attrs["already_submitted_this_window"] is True
    assert attrs["will_submit_to_engie"] is False
    with pytest.raises(HomeAssistantError, match="already sent"):
        await _stage_and_press(hass, 1310)
    assert len(StubApi.submitted) == 1


async def test_the_record_survives_a_restart(hass: HomeAssistant, loaded):
    await _stage_and_press(hass, 1300)
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    with pytest.raises(HomeAssistantError, match="already sent"):
        await _stage_and_press(hass, 1310)
    assert len(StubApi.submitted) == 1


async def test_an_index_below_the_last_one_is_refused(hass: HomeAssistant, loaded):
    with pytest.raises(HomeAssistantError, match="below the last known index"):
        await _stage_and_press(hass, 1200)
    assert StubApi.submitted == []


async def test_nothing_is_sent_outside_the_window(hass: HomeAssistant, loaded):
    with (
        patch("custom_components.engie_romania.button._today", return_value=date(2026, 11, 5)),
        pytest.raises(HomeAssistantError, match="window is closed"),
    ):
        await _stage_and_press(hass, 1300)
    assert StubApi.submitted == []


async def test_a_refusal_shows_engies_reason_and_allows_a_retry(hass: HomeAssistant, loaded):
    StubApi.reject_index = "Index prea mare"
    with pytest.raises(HomeAssistantError, match="Index prea mare"):
        await _stage_and_press(hass, 9999)
    assert hass.states.get(BUTTON).attributes["already_submitted_this_window"] is False

    StubApi.reject_index = None
    await _stage_and_press(hass, 1300)
    assert len(StubApi.submitted) == 1


async def test_the_staged_value_follows_a_newer_index_but_never_a_typo(hass: HomeAssistant, loaded):
    coordinator = loaded.runtime_data
    meter = coordinator.data[P.POC_A].meter("gaz")
    first = meter.last_index

    async def stage(value):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": NUMBER, "value": value}, blocking=True
        )

    await stage(first - 1)
    coordinator.async_set_updated_data(coordinator.data)
    await hass.async_block_till_done()
    assert float(hass.states.get(NUMBER).state) == first - 1

    meter.last_index = first + 200
    coordinator.async_set_updated_data(coordinator.data)
    await hass.async_block_till_done()
    assert float(hass.states.get(NUMBER).state) == first + 200

    # A reading already typed in, above the new index, is kept.
    await stage(first + 300)
    meter.last_index = first + 250
    coordinator.async_set_updated_data(coordinator.data)
    await hass.async_block_till_done()
    assert float(hass.states.get(NUMBER).state) == first + 300


async def test_the_staged_value_shows_the_whole_number_that_is_sent(hass: HomeAssistant, loaded):
    await hass.services.async_call(
        "number", "set_value", {"entity_id": NUMBER, "value": 1400.9}, blocking=True
    )
    assert float(hass.states.get(NUMBER).state) == 1400


@pytest.mark.parametrize(("seen", "expected"), [("same", "typed"), ("older", "last")])
async def test_after_a_restart_only_a_newer_index_replaces_a_low_value(
    hass: HomeAssistant, loaded, seen, expected
):
    from unittest.mock import AsyncMock

    from homeassistant.components.number import NumberExtraStoredData
    from homeassistant.core import State

    from custom_components.engie_romania.number import EngieReadingNumber

    last = loaded.runtime_data.data[P.POC_A].meter("gaz").last_index
    typed = last - 50
    number = EngieReadingNumber(loaded.runtime_data, loaded, P.POC_A, "gaz")
    number.hass = hass
    number.async_get_last_number_data = AsyncMock(
        return_value=NumberExtraStoredData(None, None, None, None, typed)
    )
    known = last if seen == "same" else last - 100
    number.async_get_last_state = AsyncMock(
        return_value=State(NUMBER, str(typed), {"last_known_index": known})
    )
    await number.async_added_to_hass()
    assert number.native_value == (typed if expected == "typed" else last)
    await number.async_will_remove_from_hass()
    number._call_on_remove_callbacks()


async def test_a_reading_from_elsewhere_is_announced_before_anything_is_sent(
    hass: HomeAssistant, loaded, monkeypatch
):
    """The distributor reads the meter: ENGIE's index moves while the window is open."""
    coordinator = loaded.runtime_data
    get_point = StubApi.async_get_point

    async def read_by_distributor(self, place):
        point = await get_point(self, place)
        point.meter("gaz").last_index = 1290.0
        return point

    monkeypatch.setattr(StubApi, "async_get_point", read_by_distributor)
    with patch(
        "custom_components.engie_romania.coordinator.dt_util.now", return_value=datetime(2026, 10, 25)
    ):
        await coordinator.async_refresh()
        await hass.async_block_till_done()
    attrs = hass.states.get(BUTTON).attributes
    assert attrs["engie_already_has_reading"] is True
    assert attrs["will_submit_to_engie"] is False

    with pytest.raises(HomeAssistantError, match="already has a gas reading for this period: 1290"):
        await _stage_and_press(hass, 1300)
    assert StubApi.submitted == []
    # The owner insists: the second press sends.
    await _stage_and_press(hass, 1300)
    assert len(StubApi.submitted) == 1


async def test_an_index_that_moves_outside_the_window_is_not_this_periods(loaded):
    store = loaded.runtime_data.submissions
    end = date(2026, 11, 18)
    assert store.note_index("p", "gaz", 100.0, end) is True  # first sight says nothing
    assert store.already_read("p", "gaz", end) is False
    assert store.note_index("p", "gaz", 110.0, None) is True
    assert store.already_read("p", "gaz", end) is False
    assert store.note_index("p", "gaz", 110.0, end) is False
    assert store.note_index("p", "gaz", 120.0, end) is True
    assert store.already_read("p", "gaz", end) is True
    assert store.already_read("p", "gaz", date(2026, 12, 18)) is False


async def test_engies_own_word_that_the_period_was_read_is_remembered(hass: HomeAssistant, loaded):
    reason = "Pentru acest loc de consum avem deja un index citit înregistrat. " + "Detalii. " * 30
    StubApi.submit_error = EngieAlreadyReadError(reason)
    with pytest.raises(HomeAssistantError) as err:
        await _stage_and_press(hass, 1300)
    assert reason in str(err.value)
    assert hass.states.get(BUTTON).attributes["engie_already_has_reading"] is True
    with pytest.raises(HomeAssistantError, match="already has a gas reading"):
        await _stage_and_press(hass, 1300)
