"""End-to-end setup inside a real Home Assistant, with only the HTTP client stubbed."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("homeassistant")

from homeassistant.config_entries import ConfigEntryState  # noqa: E402
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from custom_components.engie_romania.const import (  # noqa: E402
    CONF_DEVICE_ID,
    CONF_UPDATE_INTERVAL,
    DOMAIN,
)
from custom_components.engie_romania.crypto import EngieCipher, is_encrypted  # noqa: E402

from . import payloads as P  # noqa: E402
from .stub import StubApi  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_stub():
    StubApi.reset()
    yield


@pytest.fixture
async def entry(hass: HomeAssistant, enable_custom_integrations) -> MockConfigEntry:
    cipher = await EngieCipher.async_load(hass)
    return MockConfigEntry(
        domain=DOMAIN,
        title="ENGIE România — user@example.com",
        unique_id="user@example.com",
        data={
            CONF_USERNAME: "user@example.com",
            CONF_PASSWORD: cipher.encrypt("synthetic-password"),
            CONF_DEVICE_ID: "00000000-0000-0000-0000-000000000000",
            CONF_UPDATE_INTERVAL: 6,
        },
    )


@pytest.fixture
async def loaded(hass: HomeAssistant, entry: MockConfigEntry):
    entry.add_to_hass(hass)
    with (
        patch("custom_components.engie_romania.coordinator.EngieClient", StubApi),
        patch(
            "custom_components.engie_romania.coordinator.async_update_consumption_statistics",
            AsyncMock(return_value=None),
        ),
        patch("custom_components.engie_romania.sensor._today", return_value=date(2026, 10, 25)),
        patch("custom_components.engie_romania.binary_sensor._today", return_value=date(2026, 10, 25)),
        patch("custom_components.engie_romania.button._today", return_value=date(2026, 10, 25)),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        yield entry
        if entry.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(entry.entry_id)
            await hass.async_block_till_done()


async def test_the_integration_sets_up(loaded):
    assert loaded.state is ConfigEntryState.LOADED


async def test_every_place_gets_its_entities(hass: HomeAssistant, loaded):
    for poc in (P.POC_A, P.POC_B):
        for entity_id in (
            f"sensor.{DOMAIN}_{poc}_amount_due",
            f"sensor.{DOMAIN}_{poc}_last_invoice",
            f"sensor.{DOMAIN}_{poc}_due_date_relative",
            f"sensor.{DOMAIN}_{poc}_overdue",
            f"sensor.{DOMAIN}_{poc}_last_payment",
            f"sensor.{DOMAIN}_{poc}_gas_meter_index",
            f"sensor.{DOMAIN}_{poc}_gas_self_reading_window",
            f"binary_sensor.{DOMAIN}_{poc}_overdue",
            f"binary_sensor.{DOMAIN}_{poc}_gas_self_reading_open",
            f"number.{DOMAIN}_{poc}_gas_reading_to_submit",
            f"button.{DOMAIN}_{poc}_submit_gas_reading",
        ):
            assert hass.states.get(entity_id) is not None, f"{entity_id} was not created"


async def test_states_reflect_the_account(hass: HomeAssistant, loaded):
    poc = P.POC_A
    assert hass.states.get(f"sensor.{DOMAIN}_{poc}_amount_due").state == "123.45"
    assert hass.states.get(f"sensor.{DOMAIN}_{poc}_last_invoice").state == "123.45"
    assert hass.states.get(f"sensor.{DOMAIN}_{poc}_due_date_relative").state.startswith("2026-09-15")
    assert hass.states.get(f"sensor.{DOMAIN}_{poc}_last_payment").state == "200.0"
    gas = hass.states.get(f"sensor.{DOMAIN}_{poc}_gas_meter_index")
    assert gas.state == "1234.0"
    assert gas.attributes["unit_of_measurement"] == "m³"
    assert gas.attributes["device_class"] == "gas"


async def test_overdue_is_a_problem_binary_sensor(hass: HomeAssistant, loaded):
    state = hass.states.get(f"binary_sensor.{DOMAIN}_{P.POC_A}_overdue")
    assert state.state == "on"  # unpaid, due 2026-09-15, today 2026-10-25
    assert state.attributes["device_class"] == "problem"


async def test_self_reading_window_open_and_not_a_problem(hass: HomeAssistant, loaded):
    state = hass.states.get(f"binary_sensor.{DOMAIN}_{P.POC_A}_gas_self_reading_open")
    assert state.state == "on"  # window 20-31 Oct, today 25 Oct
    assert state.attributes.get("device_class") is None
    assert hass.states.get(f"sensor.{DOMAIN}_{P.POC_A}_gas_self_reading_window").state == "open"


async def test_each_place_is_its_own_device(hass: HomeAssistant, loaded):
    from homeassistant.helpers import device_registry as dr, entity_registry as er

    devices = {
        e.device_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), loaded.entry_id)
    }
    assert len(devices) == 2
    names = {dr.async_get(hass).async_get(d).name for d in devices}
    # Named by ENGIE's place number, not the address, so entity ids carry no address.
    assert names == {f"ENGIE România {P.POC_A}", f"ENGIE România {P.POC_B}"}
    amount_due = hass.states.get(f"sensor.{DOMAIN}_{P.POC_A}_amount_due")
    assert amount_due.attributes["address"].startswith("Str. Exemplu")


async def test_the_password_stays_encrypted(loaded):
    assert is_encrypted(loaded.data[CONF_PASSWORD])


async def test_unload_is_clean(hass: HomeAssistant, loaded):
    assert await hass.config_entries.async_unload(loaded.entry_id)
    await hass.async_block_till_done()
    assert loaded.state is ConfigEntryState.NOT_LOADED


async def test_older_entries_lose_the_interval_setting(loaded):
    """1.1 entries carried a user-set polling interval; core picks it now."""
    assert loaded.minor_version == 2
    assert CONF_UPDATE_INTERVAL not in loaded.data


async def test_only_a_place_that_left_the_account_can_be_deleted(hass: HomeAssistant, loaded):
    from homeassistant.helpers import device_registry as dr

    from custom_components.engie_romania import async_remove_config_entry_device

    devices = dr.async_get(hass)
    identifier = (DOMAIN, f"{loaded.entry_id}_{P.POC_B}")
    device = next(
        d
        for d in dr.async_entries_for_config_entry(devices, loaded.entry_id)
        if identifier in d.identifiers
    )
    coordinator = loaded.runtime_data

    # Listed but failing is still on the account.
    StubApi.failing_poc = P.POC_B
    await coordinator.async_refresh()
    assert not await async_remove_config_entry_device(hass, loaded, device)

    coordinator.listed_places = {P.POC_A}
    assert await async_remove_config_entry_device(hass, loaded, device)


def test_the_library_is_pinned_at_the_integration_version():
    """aioengieromania and the integration release under one version number."""
    root = Path(__file__).parent.parent
    manifest = json.loads((root / "custom_components/engie_romania/manifest.json").read_text())
    test_pins = [
        line
        for line in (root / "requirements_test.txt").read_text().splitlines()
        if line.startswith("aioengieromania")
    ]
    assert manifest["requirements"] == [f"aioengieromania=={manifest['version']}"]
    assert test_pins == manifest["requirements"]
