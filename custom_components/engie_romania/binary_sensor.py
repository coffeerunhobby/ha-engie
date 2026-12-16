"""Binary sensor platform for the ENGIE România integration.

A device-class ``problem`` entity is shown in red when ``on`` (with
``state_color: true`` on a card) — the native way to make an overdue invoice
stand out. The self-reading window is deliberately not a problem class: an open
window is useful information, not a fault.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DIVISION_NAMES

try:
    from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass
except ImportError:  # Home Assistant before 2026.10 defines it in the package itself
    from homeassistant.components.binary_sensor import (  # type: ignore[attr-defined]
        BinarySensorDeviceClass,
    )
from .coordinator import EngieConfigEntry, EngieCoordinator
from .entity import EngiePlaceEntity

PARALLEL_UPDATES = 0


def _today() -> date:
    return dt_util.now().date()


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: EngieConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = config_entry.runtime_data
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        entities: list[BinarySensorEntity] = []
        for poc, point in (coordinator.data or {}).items():
            if poc not in known:
                known.add(poc)
                entities += [
                    EngieUnpaidBinarySensor(coordinator, config_entry, poc),
                    EngieOverdueBinarySensor(coordinator, config_entry, poc),
                ]
            for meter in point.meters:
                tag = f"{poc}:self_reading_open_{meter.division}"
                if tag not in known:
                    known.add(tag)
                    entities.append(
                        EngieSelfReadingBinarySensor(
                            coordinator, config_entry, poc, meter.division
                        )
                    )
        if entities:
            async_add_entities(entities)

    _add_new()
    config_entry.async_on_unload(coordinator.async_add_listener(_add_new))


class EngieUnpaidBinarySensor(EngiePlaceEntity, BinarySensorEntity):
    """On from the moment an invoice is issued until it is paid."""

    _attr_translation_key = "unpaid_invoice"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(
        self, coordinator: EngieCoordinator, config_entry: EngieConfigEntry, poc: str
    ) -> None:
        super().__init__(coordinator, config_entry, poc, "unpaid_invoice")

    @property
    def is_on(self) -> bool | None:
        point = self._point
        return bool(point.unpaid_invoices) if point else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        point = self._point
        if point is None:
            return None
        due = point.next_due_date
        return {
            "amount_due": point.amount_due,
            "unpaid_invoices": len(point.unpaid_invoices),
            "next_due_date": due.isoformat() if due else None,
        }


class EngieOverdueBinarySensor(EngiePlaceEntity, BinarySensorEntity):
    """On when an invoice is unpaid past its due date."""

    _attr_translation_key = "overdue"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(
        self, coordinator: EngieCoordinator, config_entry: EngieConfigEntry, poc: str
    ) -> None:
        super().__init__(coordinator, config_entry, poc, "overdue")
        self._attr_unique_id = f"{self._device_id}_overdue_binary"

    @property
    def is_on(self) -> bool | None:
        point = self._point
        return bool(point.overdue_invoices(_today())) if point else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        point = self._point
        if point is None:
            return None
        overdue = point.overdue_invoices(_today())
        due_dates = [i.due_date for i in overdue if i.due_date]
        return {
            "amount_due": point.amount_due,
            "overdue_invoices": len(overdue),
            "oldest_due_date": min(due_dates).isoformat() if due_dates else None,
        }


class EngieSelfReadingBinarySensor(EngiePlaceEntity, BinarySensorEntity):
    """On while the self-reading window for one metered service is open."""


    def __init__(
        self,
        coordinator: EngieCoordinator,
        config_entry: EngieConfigEntry,
        poc: str,
        division: str,
    ) -> None:
        name = DIVISION_NAMES.get(division, division)
        super().__init__(
            coordinator, config_entry, poc, f"self_reading_open_{name}"
        )
        self._attr_unique_id = f"{self._device_id}_self_reading_open_{name}_binary"
        self._attr_translation_key = f"self_reading_open_{name}"
        self._division = division

    @property
    def available(self) -> bool:
        point = self._point
        return super().available and point is not None and point.meter(self._division) is not None

    @property
    def is_on(self) -> bool | None:
        point = self._point
        meter = point.meter(self._division) if point else None
        return meter.self_read_open(_today()) if meter else None
