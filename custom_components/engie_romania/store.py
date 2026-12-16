"""On-disk record of which self-reading windows already have a reading.

ENGIE accepts one self-reading per window. Remembering the window (by its end
date) per place and metered service lets the submit button refuse a second
send — a double press, or a press after a restart — instead of sending again.

A reading can also come from elsewhere: the distributor reads the meter, or the
customer uses the app. It shows as a new last index while the window is open.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import STORAGE_KEY_SUBMISSIONS, STORAGE_VERSION


class EngieSubmissionStore:
    """``{poc: {division: {...}}}`` for one config entry.

    ``window_end``, ``index`` and ``at`` describe the last index sent from here;
    ``seen_index`` is ENGIE's last index and ``read_window_end`` the last window
    in which ENGIE got a reading.
    """

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{STORAGE_KEY_SUBMISSIONS}.{entry_id}"
        )
        self._data: dict[str, dict[str, dict[str, Any]]] = {}

    async def async_load(self) -> None:
        self._data = await self._store.async_load() or {}

    async def async_save(self) -> None:
        await self._store.async_save(self._data)

    async def async_remove(self) -> None:
        await self._store.async_remove()

    def last(self, poc: str, division: str) -> dict[str, Any] | None:
        """The last index sent from here, if any."""
        record = self._data.get(poc, {}).get(division, {})
        return record if "index" in record else None

    def already_submitted(self, poc: str, division: str, window_end: date | None) -> bool:
        last = self.last(poc, division)
        return bool(last and window_end and last.get("window_end") == window_end.isoformat())

    def mark_submitted(
        self, poc: str, division: str, window_end: date | None, index: int, at: str
    ) -> None:
        self._record(poc, division).update(
            window_end=window_end.isoformat() if window_end else None, index=index, at=at
        )

    def _record(self, poc: str, division: str) -> dict[str, Any]:
        return self._data.setdefault(poc, {}).setdefault(division, {})

    def already_read(self, poc: str, division: str, window_end: date | None) -> bool:
        record = self._data.get(poc, {}).get(division, {})
        return bool(window_end and record.get("read_window_end") == window_end.isoformat())

    def mark_read(self, poc: str, division: str, window_end: date | None) -> None:
        if window_end:
            self._record(poc, division)["read_window_end"] = window_end.isoformat()

    def note_index(
        self, poc: str, division: str, index: float | None, open_until: date | None
    ) -> bool:
        """Remember ENGIE's last index; True when there is something to save.

        ``open_until`` is the end of the window when it is open now: an index that
        changes then is this period's reading.
        """
        if index is None:
            return False
        record = self._record(poc, division)
        seen = record.get("seen_index")
        if seen == index:
            return False
        record["seen_index"] = index
        if seen is not None:
            self.mark_read(poc, division, open_until)
        return True
