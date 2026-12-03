"""Aqualia integration."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .api import AqualiaClient
from .const import CARD_URL, CONF_NIF, DOMAIN, PLATFORMS, VERSION
from .coordinator import AqualiaDataUpdateCoordinator
from .statistics import async_clear_statistics

_LOGGER = logging.getLogger(__name__)

_CARD_FILE = Path(__file__).parent / "frontend" / "aqualia-card.js"
_CARD_REGISTERED = f"{DOMAIN}_card_registered"


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the dashboard cards and load them on every frontend.

    Once per HA run: aiohttp refuses to register the same route twice, and
    entries reload on every options change.  The version in the URL makes
    browsers drop the cached script after an update.  A failure here only
    costs the cards, never the sensors.
    """
    if hass.data.get(_CARD_REGISTERED):
        return
    try:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, str(_CARD_FILE), True)]
        )
        add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
    except Exception as err:  # noqa: BLE001 - cards are optional
        _LOGGER.warning("No se pudieron registrar las tarjetas de Aqualia: %s", err)
        return
    hass.data[_CARD_REGISTERED] = True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Aqualia from a config entry."""

    client = AqualiaClient(entry.data[CONF_NIF], entry.data[CONF_PASSWORD])
    coordinator = AqualiaDataUpdateCoordinator(hass, entry, client)
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        # Close the requests session before the exception propagates, otherwise
        # a failed setup (auth failure, network outage) leaks an open pool that
        # HA's retry will never reach.
        await hass.async_add_executor_job(client.close)
        raise

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await _async_register_card(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry so a new poll interval or history depth takes effect."""

    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await hass.async_add_executor_job(coordinator.client.close)
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Delete the dated statistic with the entry: a re-added contract gets a new id."""

    await async_clear_statistics(hass, entry)
