"""Diagnostics for Aqualia: what the integration sees, with identifiers redacted."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .const import (
    CONF_CAC_CODE,
    CONF_CONTRACT_CODE,
    CONF_CONTRACT_NUMBER,
    CONF_INSTALLATION_CODE,
    CONF_MUNICIPALITY_CODE,
    CONF_NIF,
    DOMAIN,
)

TO_REDACT = {
    CONF_NIF,
    CONF_PASSWORD,
    CONF_CAC_CODE,
    CONF_CONTRACT_CODE,
    CONF_CONTRACT_NUMBER,
    CONF_INSTALLATION_CODE,
    CONF_MUNICIPALITY_CODE,
    # The same identifiers as the API spells them, should a raw reading carry them.
    "CacCode",
    "ContractCode",
    "ContractNumber",
    "InstallationCode",
    "MunicipalityCode",
}

# Raw readings are only useful to see the API's shape; the tail is enough.
_SAMPLE_READINGS = 5


def _jsonable(value: Any) -> Any:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""

    coordinator = hass.data[DOMAIN][entry.entry_id]
    data: dict[str, Any] = coordinator.data or {}
    readings = data.get("readings") or []

    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "last_error": coordinator.last_error,
            "last_success_time": _jsonable(coordinator.last_success_time),
            "update_interval": str(coordinator.update_interval),
            "last_invoice_fetch": _jsonable(coordinator._last_invoice_fetch),
        },
        "metrics": {
            key: _jsonable(value)
            for key, value in data.items()
            if key not in ("readings", "daily_history", "invoice_history")
        },
        "daily_history_days": len(data.get("daily_history") or []),
        "invoice_history": data.get("invoice_history") or [],
        "readings_count": len(readings),
        "readings_tail": async_redact_data(readings[-_SAMPLE_READINGS:], TO_REDACT),
    }
