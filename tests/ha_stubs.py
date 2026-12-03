"""Minimal Home Assistant stubs so sensor.py can be imported without HA installed."""

from enum import StrEnum
from types import ModuleType
from typing import Generic, TypeVar
import sys

_T = TypeVar("_T")


class SensorDeviceClass(StrEnum):
    MONETARY = "monetary"
    TIMESTAMP = "timestamp"
    WATER = "water"


class SensorStateClass(StrEnum):
    MEASUREMENT = "measurement"
    TOTAL = "total"
    TOTAL_INCREASING = "total_increasing"


class SensorEntity:
    _attr_unique_id: str | None = None
    _attr_has_entity_name: bool = False
    _attr_name: str | None = None
    _attr_device_info: dict | None = None
    _attr_native_unit_of_measurement: str | None = None
    _attr_device_class: SensorDeviceClass | None = None
    _attr_state_class: SensorStateClass | None = None
    _attr_icon: str | None = None
    _attr_translation_key: str | None = None


class CoordinatorEntity(Generic[_T]):
    def __init__(self, coordinator):
        self.coordinator = coordinator

    def __class_getitem__(cls, item):
        return cls

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success


class ConfigEntry:
    def __init__(self, entry_id: str = "", data: dict | None = None, options: dict | None = None):
        self.entry_id = entry_id
        self.data = data or {}
        self.options = options or {}

    def add_update_listener(self, listener):
        self._listener = listener
        return lambda: None

    def async_on_unload(self, func):
        return func


class ConfigFlowResult(dict):
    """Stub result: HA returns a typed dict; asserting on keys is enough here."""


class _FlowBase:
    """Shared stub behaviour for ConfigFlow and OptionsFlow."""

    hass = None
    context: dict = {}

    def __init_subclass__(cls, **kwargs):
        # Absorbs `domain=DOMAIN` from `class Foo(ConfigFlow, domain=...)`.
        super().__init_subclass__()

    def async_show_form(
        self, *, step_id, data_schema=None, errors=None, description_placeholders=None
    ) -> ConfigFlowResult:
        return ConfigFlowResult(
            type="form",
            step_id=step_id,
            data_schema=data_schema,
            errors=errors or {},
            description_placeholders=description_placeholders,
        )

    def async_create_entry(self, *, title, data) -> ConfigFlowResult:
        return ConfigFlowResult(type="create_entry", title=title, data=data)

    def async_abort(self, *, reason) -> ConfigFlowResult:
        return ConfigFlowResult(type="abort", reason=reason)


class ConfigFlow(_FlowBase):
    unique_id: str | None = None

    async def async_set_unique_id(self, unique_id):
        self.unique_id = unique_id
        return None

    def _abort_if_unique_id_configured(self):
        return None


class OptionsFlow(_FlowBase):
    pass


def callback(func):
    """HA's @callback marker — a no-op for tests."""
    return func


class UpdateFailed(Exception):
    pass


class ConfigEntryAuthFailed(Exception):
    pass


PERCENTAGE = "%"

REDACTED = "**REDACTED**"


def async_redact_data(data, to_redact):
    """Mirror of homeassistant.components.diagnostics.async_redact_data."""
    if isinstance(data, list):
        return [async_redact_data(item, to_redact) for item in data]
    if not isinstance(data, dict):
        return data
    return {
        key: REDACTED
        if key in to_redact and value is not None
        else async_redact_data(value, to_redact)
        for key, value in data.items()
    }


class StaticPathConfig:
    def __init__(self, url_path, path, cache_headers=True):
        self.url_path = url_path
        self.path = path
        self.cache_headers = cache_headers


def add_extra_js_url(hass, url, es5=False):
    hass.extra_js_urls = [*getattr(hass, "extra_js_urls", []), url]


class UnitOfVolume:
    LITERS = "L"


class StatisticMeanType:
    NONE = 0


class VolumeConverter:
    UNIT_CLASS = "volume"


class FakeRecorder:
    """Stands in for the recorder instance and its statistics store."""

    def __init__(self):
        self.last: dict = {}
        self.added: list = []
        self.cleared: list = []

    async def async_add_executor_job(self, func, *args):
        return func(*args)

    def async_clear_statistics(self, ids):
        self.cleared.extend(ids)


RECORDER = FakeRecorder()


def get_instance(hass):
    return RECORDER


def get_last_statistics(hass, number, statistic_id, convert_units, types):
    return RECORDER.last


def async_add_external_statistics(hass, metadata, statistics):
    RECORDER.added.append((metadata, list(statistics)))


def _install():
    """Install stubs into sys.modules so sensor.py imports succeed."""
    def _mod(name: str) -> ModuleType:
        m = ModuleType(name)
        sys.modules[name] = m
        return m

    sensor_mod = _mod("homeassistant.components.sensor")
    sensor_mod.SensorDeviceClass = SensorDeviceClass
    sensor_mod.SensorEntity = SensorEntity
    sensor_mod.SensorStateClass = SensorStateClass

    class DataUpdateCoordinator(Generic[_T]):
        pass

    diag_mod = _mod("homeassistant.components.diagnostics")
    diag_mod.async_redact_data = async_redact_data

    http_mod = _mod("homeassistant.components.http")
    http_mod.StaticPathConfig = StaticPathConfig

    frontend_mod = _mod("homeassistant.components.frontend")
    frontend_mod.add_extra_js_url = add_extra_js_url

    recorder_mod = _mod("homeassistant.components.recorder")
    recorder_mod.get_instance = get_instance
    models_mod = _mod("homeassistant.components.recorder.models")
    models_mod.StatisticMeanType = StatisticMeanType
    stats_mod = _mod("homeassistant.components.recorder.statistics")
    stats_mod.get_last_statistics = get_last_statistics
    stats_mod.async_add_external_statistics = async_add_external_statistics
    _mod("homeassistant.util")
    conv_mod = _mod("homeassistant.util.unit_conversion")
    conv_mod.VolumeConverter = VolumeConverter

    coord_mod = _mod("homeassistant.helpers.update_coordinator")
    coord_mod.CoordinatorEntity = CoordinatorEntity
    coord_mod.DataUpdateCoordinator = DataUpdateCoordinator
    coord_mod.UpdateFailed = UpdateFailed

    const_mod = _mod("homeassistant.const")
    const_mod.PERCENTAGE = PERCENTAGE
    const_mod.UnitOfVolume = UnitOfVolume
    const_mod.CONF_PASSWORD = "password"

    cfg_mod = _mod("homeassistant.config_entries")
    cfg_mod.ConfigEntry = ConfigEntry
    cfg_mod.ConfigEntryAuthFailed = ConfigEntryAuthFailed
    cfg_mod.ConfigFlow = ConfigFlow
    cfg_mod.ConfigFlowResult = ConfigFlowResult
    cfg_mod.OptionsFlow = OptionsFlow

    exc_mod = _mod("homeassistant.exceptions")
    exc_mod.ConfigEntryAuthFailed = ConfigEntryAuthFailed

    core_mod = _mod("homeassistant.core")
    core_mod.HomeAssistant = object
    core_mod.callback = callback

    entity_platform_mod = _mod("homeassistant.helpers.entity_platform")
    entity_platform_mod.AddEntitiesCallback = object

    for name in ["homeassistant", "homeassistant.helpers", "homeassistant.components"]:
        if name not in sys.modules:
            _mod(name)

    # `from homeassistant import config_entries` reads the package attribute.
    sys.modules["homeassistant"].config_entries = cfg_mod
    sys.modules["homeassistant"].core = core_mod
