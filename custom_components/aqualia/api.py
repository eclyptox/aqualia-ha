"""Aqualia API client and consumption parsing."""

from __future__ import annotations

import base64
import json
import logging
import os
import time
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import requests

_LOGGER = logging.getLogger(__name__)

_OAEP_SHA256 = padding.OAEP(
    mgf=padding.MGF1(algorithm=hashes.SHA256()),
    algorithm=hashes.SHA256(),
    label=None,
)
# ResponseCode the web app maps to "usuario o contraseña incorrectos".
_LOGIN_INVALID_CREDENTIALS = "99980"

# Aqualia rate-limits logins per account.  HA rebuilds the client on every
# setup retry (every 1-2 min), which is enough to keep the block alive
# indefinitely, so the pause after a 429 lives at module level, keyed by NIF.
_LOGIN_COOLDOWN = timedelta(minutes=30)
_LOGIN_COOLDOWN_UNTIL: dict[str, datetime] = {}


def _retry_after(response: Any) -> timedelta:
    """Honour a numeric Retry-After header, else fall back to the default pause."""
    value = str(getattr(response, "headers", {}).get("Retry-After", "")).strip()
    if value.isdigit():
        return timedelta(seconds=int(value))
    return _LOGIN_COOLDOWN


class AqualiaApiError(Exception):
    """Base API error."""


class AqualiaAuthError(AqualiaApiError):
    """Authentication failed."""


class AqualiaRateLimitError(AqualiaApiError):
    """Aqualia answered 429; retrying immediately only prolongs the block."""


class AqualiaClient:
    """Small synchronous client for Aqualia's virtual office API."""

    BASE_URL = "https://oficinavirtualapi.aqualia.es/ofcvirtual"
    LOGIN_URL = f"{BASE_URL}/auth/v1/api/auth/Auth/Login"
    CONSUMPTION_URL = (
        f"{BASE_URL}/meter/v1/api/meter/Meter/GetContractConsumptionCurve"
    )
    CONTRACTS_URL = (
        f"{BASE_URL}/contract/v1/api/contract/Contract/GetUserLinkedContracts"
    )
    INVOICES_URL = (
        f"{BASE_URL}/invoice/v1/api/invoice/Invoice/GetList"
    )
    WEB_CONFIG_URL = "https://oficinavirtual.aqualia.es/config/config.json"

    def __init__(self, nif: str, password: str) -> None:
        self.nif = nif
        self.password = password
        self.session = requests.Session()
        self.token: str | None = None
        self.token_expires_at: datetime | None = None
        self._public_key: RSAPublicKey | None = None

    def _get_common_headers(self) -> dict[str, str]:
        return {
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "es-es",
            "Application-Id": "1",
            "Country": "34",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest",
            "Origin": "https://oficinavirtual.aqualia.es",
            "Referer": "https://oficinavirtual.aqualia.es/",
        }

    def _get_public_key(self) -> RSAPublicKey:
        """Return the RSA key the web app uses to encrypt auth fields.

        It is read from the web app's own config (``pkEnc``, base64 of a PEM)
        instead of being hard-coded, so a key rotation on Aqualia's side does
        not break the integration.
        """
        if self._public_key is not None:
            return self._public_key

        response = self.session.get(
            self.WEB_CONFIG_URL, headers=self._get_common_headers(), timeout=10
        )
        response.raise_for_status()
        encoded = (response.json() or {}).get("pkEnc")
        if not encoded:
            raise AqualiaApiError("La configuración web de Aqualia no trae pkEnc")
        try:
            key = serialization.load_pem_public_key(base64.b64decode(encoded))
        except Exception as err:  # noqa: BLE001 - malformed key from server
            raise AqualiaApiError(f"pkEnc de Aqualia no válida: {err}") from err
        if not isinstance(key, RSAPublicKey):
            raise AqualiaApiError("pkEnc de Aqualia no es una clave RSA")
        self._public_key = key
        return key

    def _encrypt_field(self, value: bytes) -> str:
        return base64.b64encode(
            self._get_public_key().encrypt(value, _OAEP_SHA256)
        ).decode()

    def _login(self) -> None:
        # Since Nov 2026 the auth endpoint rejects plain credentials ("The User
        # parameter does not meet the encryption criteria").  Mirror the web
        # app: RSA-OAEP each field, send a random AES key the same way, and
        # decrypt the AES-GCM ``Payload`` that comes back.
        aes_key = os.urandom(32)
        body = {
            "LoginType": 1,
            "User": self._encrypt_field(self.nif.encode()),
            "Password": self._encrypt_field(self.password.encode()),
            "SessionKey": self._encrypt_field(aes_key),
        }
        response = self.session.post(
            self.LOGIN_URL,
            json=body,
            headers=self._get_common_headers(),
            timeout=10,
        )
        if response.status_code in (401, 403):
            raise AqualiaAuthError("Credenciales de Aqualia inválidas")
        if response.status_code == 429:
            until = datetime.now(UTC) + _retry_after(response)
            _LOGIN_COOLDOWN_UNTIL[self.nif] = until
            raise AqualiaRateLimitError(
                "Aqualia está limitando los logins (429 Too Many Requests); "
                f"no se reintenta hasta {until.isoformat(timespec='minutes')}"
            )
        response.raise_for_status()

        data = self._decrypt_payload(response.json(), aes_key)
        token = data.get("Token")
        if not token:
            code = str(data.get("ResponseCode") or "")
            if code == _LOGIN_INVALID_CREDENTIALS:
                raise AqualiaAuthError("Credenciales de Aqualia inválidas")
            raise AqualiaApiError(
                f"Login de Aqualia sin Token (ResponseCode={code or 'n/a'})"
            )

        self.token = token
        expires_at = datetime.now(UTC) + timedelta(hours=8)
        server_expiry = _parse_datetime(data.get("TokenExpirationDate"))
        if server_expiry is not None and server_expiry < expires_at:
            expires_at = server_expiry
        self.token_expires_at = expires_at
        _LOGGER.debug("Aqualia login completed")

    @staticmethod
    def _decrypt_payload(response_json: Any, aes_key: bytes) -> dict[str, Any]:
        payload = (
            response_json.get("Payload") if isinstance(response_json, dict) else None
        )
        if not payload:
            raise AqualiaApiError("Respuesta de login de Aqualia sin Payload cifrado")
        try:
            blob = base64.b64decode(payload)
            plain = AESGCM(aes_key).decrypt(blob[:12], blob[12:], None)
            data = json.loads(plain)
        except Exception as err:  # noqa: BLE001 - corrupt/unexpected payload
            raise AqualiaApiError(f"No se pudo descifrar el login: {err}") from err
        if not isinstance(data, dict):
            raise AqualiaApiError("Payload de login de Aqualia inesperado")
        return data

    def _ensure_token(self) -> None:
        if (
            self.token
            and self.token_expires_at
            and datetime.now(UTC) < self.token_expires_at - timedelta(minutes=5)
        ):
            return

        blocked_until = _LOGIN_COOLDOWN_UNTIL.get(self.nif)
        if blocked_until is not None:
            if datetime.now(UTC) < blocked_until:
                raise AqualiaRateLimitError(
                    "Login de Aqualia en pausa tras un 429 hasta "
                    f"{blocked_until.isoformat(timespec='minutes')}"
                )
            del _LOGIN_COOLDOWN_UNTIL[self.nif]

        backoff_times = [5, 15, 60]
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                self._login()
                return
            except (AqualiaAuthError, AqualiaRateLimitError):
                # Retrying a 429 only extends the block: HA's setup retry
                # already re-runs us with its own backoff.
                raise
            except Exception as err:  # noqa: BLE001 - convert library errors.
                last_error = err
                if attempt < 2:
                    time.sleep(backoff_times[attempt])

        raise AqualiaApiError(f"Login falló después de reintentos: {last_error}")

    def get_consumption(
        self,
        *,
        date_from: datetime,
        date_to: datetime,
        cac_code: int,
        contract_code: int,
        installation_code: int,
        contract_number: str,
    ) -> list[dict[str, Any]]:
        """Return raw consumption readings for a date range."""

        self._ensure_token()
        readings = self._request_consumption(
            date_from=date_from,
            date_to=date_to,
            cac_code=cac_code,
            contract_code=contract_code,
            installation_code=installation_code,
            contract_number=contract_number,
        )
        if readings is not None:
            return readings

        self.token = None
        self.token_expires_at = None
        self._ensure_token()
        readings = self._request_consumption(
            date_from=date_from,
            date_to=date_to,
            cac_code=cac_code,
            contract_code=contract_code,
            installation_code=installation_code,
            contract_number=contract_number,
        )
        if readings is None:
            raise AqualiaAuthError("Token expirado o rechazado por Aqualia")
        return readings

    def _request_consumption(
        self,
        *,
        date_from: datetime,
        date_to: datetime,
        cac_code: int,
        contract_code: int,
        installation_code: int,
        contract_number: str,
    ) -> list[dict[str, Any]] | None:
        headers = self._get_common_headers()
        headers["Authorization"] = f"Bearer {self.token}"
        body = {
            "DateFrom": _format_aqualia_datetime(date_from),
            "DateTo": _format_aqualia_datetime(date_to),
            "Contract": {
                "CacCode": cac_code,
                "ContractCode": contract_code,
                "InstallationCode": installation_code,
                "ContractNumber": contract_number,
            },
        }
        response = self.session.post(
            self.CONSUMPTION_URL,
            json=body,
            headers=headers,
            timeout=10,
        )
        if response.status_code == 401:
            return None
        if response.status_code in (403,):
            raise AqualiaAuthError("Aqualia rechazó la autenticación")
        response.raise_for_status()

        data = response.json()
        if isinstance(data, list):
            return data
        return data.get("ConsumptionCurves") or data.get("Data") or []

    def fetch_metrics(
        self,
        *,
        days_back: int,
        cac_code: int,
        contract_code: int,
        installation_code: int,
        contract_number: str,
        tz: tzinfo | None = None,
    ) -> dict[str, Any]:
        """Fetch readings and return parsed metrics plus the raw readings list."""

        date_to = datetime.now(UTC)
        date_from = date_to - timedelta(days=days_back)
        readings = self.get_consumption(
            date_from=date_from,
            date_to=date_to,
            cac_code=cac_code,
            contract_code=contract_code,
            installation_code=installation_code,
            contract_number=contract_number,
        )
        return {"readings": readings, **ConsumptionParser(readings, tz=tz).parse()}

    def get_contracts(self) -> list[dict[str, Any]] | None:
        """Return contracts for the authenticated user.

        Propagates AqualiaAuthError so callers can surface bad credentials.
        Returns None when the endpoint is unavailable (caller falls back to
        manual entry).
        """
        self._ensure_token()
        headers = self._get_common_headers()
        headers["Authorization"] = f"Bearer {self.token}"
        try:
            response = self.session.get(
                self.CONTRACTS_URL, headers=headers, timeout=10
            )
            if response.status_code in (401, 403, 404, 405):
                return None
            response.raise_for_status()
            data = response.json()
            details = data.get("ContractDetails", [])
            if not isinstance(details, list) or not details:
                return None
            # Flatten: merge ContractInfo fields with the address for display.
            # We capture the full ContractIdentifier so the invoice API works
            # without asking the user to enter these values manually.
            contracts = []
            for item in details:
                info = item.get("ContractInfo", {})
                contracts.append({
                    "CacCode": info.get("CacCode"),
                    "ContractCode": info.get("ContractCode"),
                    "InstallationCode": info.get("InstallationCode"),
                    "ContractNumber": info.get("ContractNumber"),
                    "MunicipalityCode": str(info.get("MunicipalityCode", "")),
                    "EntryDate": str(info.get("EntryDate", "")),
                    "ContractStatusCode": info.get("ContractStatusCode", 0) or 0,
                    "ContractStatus": str(info.get("ContractStatus", "")),
                    "Address": item.get("SupplyAddress", ""),
                })
            return contracts
        except AqualiaAuthError:
            raise
        except Exception:  # noqa: BLE001 - treat all other errors as unavailable
            return None

    def get_invoices(
        self,
        *,
        start_date: datetime,
        end_date: datetime,
        cac_code: int,
        contract_code: int,
        installation_code: int,
        contract_number: str,
        municipality_code: str = "",
        entry_date: str = "",
        contract_status_code: int = 0,
        contract_status: str = "",
    ) -> list[dict[str, Any]]:
        """Return payment documents for the given date range."""
        self._ensure_token()
        documents = self._request_invoices(
            start_date=start_date,
            end_date=end_date,
            cac_code=cac_code,
            contract_code=contract_code,
            installation_code=installation_code,
            contract_number=contract_number,
            municipality_code=municipality_code,
            entry_date=entry_date,
            contract_status_code=contract_status_code,
            contract_status=contract_status,
        )
        if documents is not None:
            return documents

        self.token = None
        self.token_expires_at = None
        self._ensure_token()
        documents = self._request_invoices(
            start_date=start_date,
            end_date=end_date,
            cac_code=cac_code,
            contract_code=contract_code,
            installation_code=installation_code,
            contract_number=contract_number,
            municipality_code=municipality_code,
            entry_date=entry_date,
            contract_status_code=contract_status_code,
            contract_status=contract_status,
        )
        if documents is None:
            raise AqualiaAuthError("Token expirado o rechazado por Aqualia")
        return documents

    def _request_invoices(
        self,
        *,
        start_date: datetime,
        end_date: datetime,
        cac_code: int,
        contract_code: int,
        installation_code: int,
        contract_number: str,
        municipality_code: str,
        entry_date: str,
        contract_status_code: int,
        contract_status: str,
    ) -> list[dict[str, Any]] | None:
        headers = self._get_common_headers()
        headers["Authorization"] = f"Bearer {self.token}"
        body = {
            "StartDate": _format_aqualia_datetime(start_date),
            "EndDate": _format_aqualia_datetime(end_date),
            "ContractIdentifier": {
                "CacCode": cac_code,
                "ContractCode": contract_code,
                "ContractNumber": contract_number,
                "InstallationCode": installation_code,
                "MunicipalityCode": municipality_code,
                "EntryDate": entry_date,
                "ContractStatusCode": contract_status_code,
                "ContractStatus": contract_status,
                "styleClass": "",
            },
            "HasDebt": None,
        }
        response = self.session.post(
            self.INVOICES_URL,
            json=body,
            headers=headers,
            timeout=30,
        )
        if response.status_code == 401:
            return None
        if response.status_code == 403:
            raise AqualiaAuthError("Aqualia rechazó la autenticación")
        response.raise_for_status()
        return response.json().get("PaymentDocuments", [])

    def close(self) -> None:
        self.session.close()


class ConsumptionParser:
    """Parse Aqualia readings into Home Assistant sensor metrics.

    API field names (confirmed from GetContractConsumptionCurve response):
      DateTimeConsumptionCurve  — ISO datetime of the reading
      ConsumptionValue          — litres consumed in this interval
      ReadingIndex              — cumulative meter total (odometer-style)

    Readings whose date is missing or unparseable are dropped with a warning
    rather than raising: a single malformed entry must not freeze every sensor.

    Days without a meter read come as placeholders with ``ConsumptionValue``
    *and* ``ReadingIndex`` 0; the next real reading carries their litres.
    They are dropped so that reading counts as batched (gap > 1) instead of
    as a one-day spike.  A real zero-consumption day keeps its index.

    ``tz`` is the Home Assistant timezone, used for the calendar-bound metrics
    (today / this month).  Defaults to UTC, which is only correct for users
    actually running in UTC.
    """

    HISTORY_DAYS = 60

    _DATE = "DateTimeConsumptionCurve"
    _VALUE = "ConsumptionValue"
    _INDEX = "ReadingIndex"

    def __init__(
        self,
        readings: list[dict[str, Any]] | None,
        tz: tzinfo | None = None,
    ) -> None:
        self.tz = tz or UTC
        # Parse each date once and keep it alongside the reading, so the
        # metric methods below never re-parse and never hit a bad value.
        pairs: list[tuple[datetime, dict[str, Any]]] = []
        for item in readings or []:
            parsed = _parse_datetime(item.get(self._DATE))
            if parsed is None:
                _LOGGER.warning(
                    "Ignorando lectura de Aqualia con fecha inválida: %r",
                    item.get(self._DATE),
                )
                continue
            if self._is_placeholder(item):
                _LOGGER.debug("Ignorando día sin lectura de Aqualia: %s", parsed)
                continue
            pairs.append((parsed, item))
        pairs.sort(key=lambda pair: pair[0])
        self._dates: list[datetime] = [date for date, _ in pairs]
        self.readings: list[dict[str, Any]] = [reading for _, reading in pairs]

    @classmethod
    def _is_placeholder(cls, item: dict[str, Any]) -> bool:
        """True for a day Aqualia has no meter read for (value 0, index 0)."""
        return not _to_float(item.get(cls._VALUE)) and _to_float(
            item.get(cls._INDEX), None
        ) == 0

    def parse(self) -> dict[str, Any]:
        if not self.readings:
            return {
                "last_value": None,
                "reading_index": None,
                "last_reading_date": None,
                "reading_gap_days": None,
                "daily_normalized": None,
                "today_consumption": None,
                "monthly_total": None,
                "avg_daily_30d": None,
                "ratio_vs_avg": None,
                "days_since_reading": None,
                "daily_history": [],
            }

        return {
            "last_value": self._last_value(),
            "reading_index": self._reading_index(),
            "last_reading_date": self._last_reading_date(),
            "reading_gap_days": self._reading_gap_days(),
            "daily_normalized": self._daily_normalized(),
            "today_consumption": self._today_consumption(),
            "monthly_total": self._monthly_total(),
            "avg_daily_30d": self._avg_daily_30d(),
            "ratio_vs_avg": self._ratio_vs_avg(),
            "days_since_reading": self._days_since_reading(),
            "daily_history": self._daily_history(),
        }

    def _last_value(self) -> float:
        return _to_float(self.readings[-1].get(self._VALUE))

    def _reading_index(self) -> float | None:
        val = _to_float(self.readings[-1].get(self._INDEX))
        # Return None when missing or zero so the cumulative sensor stays
        # unavailable rather than emitting 0 — a transient 0 from the API
        # would otherwise cause total_increasing to count the full meter
        # value as new consumption when the real reading returns.
        return val or None

    def _last_reading_date(self) -> datetime:
        return self._dates[-1]

    def _reading_gap_days(self) -> int:
        if len(self._dates) < 2:
            return 1
        return max(1, (self._dates[-1] - self._dates[-2]).days)

    def _daily_normalized(self) -> float:
        return self._last_value() / self._reading_gap_days()

    def _today_consumption(self) -> float:
        today = datetime.now(self.tz).date()
        return sum(
            _to_float(reading.get(self._VALUE))
            for date, reading in zip(self._dates, self.readings)
            if date.astimezone(self.tz).date() == today
        )

    def _monthly_total(self) -> float:
        now = datetime.now(self.tz)
        month_start = datetime(now.year, now.month, 1, tzinfo=self.tz)
        return sum(
            _to_float(reading.get(self._VALUE))
            for date, reading in zip(self._dates, self.readings)
            if date >= month_start
        )

    def _gap_days(self, index: int) -> int:
        """Days covered by reading ``index`` (1 for the first one we have)."""
        if index == 0:
            return 1
        return max(1, (self._dates[index] - self._dates[index - 1]).days)

    def _avg_daily_30d(self) -> float | None:
        """Litres per day over the last 30 days, weighted by the days covered.

        A batched reading (300 L over 3 days) weighs three days, not one:
        averaging per-reading rates would let a single 1-day reading count as
        much as a 3-day one.  None when no reading falls inside the window.
        """
        thirty_days_ago = datetime.now(UTC) - timedelta(days=30)
        liters = 0.0
        days = 0
        for index, date_ in enumerate(self._dates):
            if date_ < thirty_days_ago:
                continue
            liters += _to_float(self.readings[index].get(self._VALUE))
            days += self._gap_days(index)
        return liters / days if days else None

    def _ratio_vs_avg(self) -> float | None:
        average = self._avg_daily_30d()
        if not average or average <= 0:
            return None
        return (self._daily_normalized() / average) * 100

    def daily_totals(self) -> dict[date, tuple[float, bool]]:
        """Litres per local day for every reading: ``{day: (litres, estimated)}``.

        Batched readings are spread evenly over the days they cover (the same
        normalisation as ``daily_normalized``) and those days are flagged
        estimated.  A reading is filed under its own local day, like
        ``today_consumption``.
        """
        totals: dict[date, float] = {}
        estimated: set[date] = set()
        for index, (date_, reading) in enumerate(zip(self._dates, self.readings)):
            gap = self._gap_days(index)
            share = _to_float(reading.get(self._VALUE)) / gap
            day = date_.astimezone(self.tz).date()
            for offset in range(gap):
                covered = day - timedelta(days=offset)
                totals[covered] = totals.get(covered, 0.0) + share
                if gap > 1:
                    estimated.add(covered)
        return {day: (totals[day], day in estimated) for day in sorted(totals)}

    def _daily_history(self) -> list[dict[str, Any]]:
        """``daily_totals`` for the last ``HISTORY_DAYS`` days, as a chart series."""
        cutoff = datetime.now(self.tz).date() - timedelta(days=self.HISTORY_DAYS)
        history: list[dict[str, Any]] = []
        for day, (liters, is_estimated) in self.daily_totals().items():
            if day <= cutoff:
                continue
            point: dict[str, Any] = {"date": day.isoformat(), "liters": round(liters, 1)}
            if is_estimated:
                point["estimated"] = True
            history.append(point)
        return history

    def _days_since_reading(self) -> int:
        return max(0, (datetime.now(UTC) - self._last_reading_date()).days)


class InvoiceParser:
    """Parse Aqualia PaymentDocuments into Home Assistant sensor metrics.

    water_price_per_m3 is an *effective* price (fixed charges + variable
    cost) computed by dividing the average invoice amount by the estimated
    water volume consumed during a typical billing period.  It is useful
    as a price sensor for the HA Energy Dashboard, but does not reflect the
    marginal per-m³ tariff shown on the invoice breakdown.

    Every field is read defensively: the API returns explicit nulls for
    amounts and dates on some documents, and a TypeError here would stall
    invoice refreshes indefinitely behind the coordinator's cache.
    """

    _TYPICAL_BILLING_DAYS = 61  # Aqualia bills every ~2 months
    HISTORY_SIZE = 12  # two years of bimonthly invoices

    def __init__(
        self,
        documents: list[dict[str, Any]] | None,
        avg_daily_liters: float | None = None,
    ) -> None:
        self.documents = sorted(
            documents or [],
            key=lambda d: str(d.get("IssueDate") or ""),
            reverse=True,
        )
        self.avg_daily_liters = avg_daily_liters

    def parse(self) -> dict[str, Any]:
        if not self.documents:
            return {
                "latest_invoice_amount": None,
                "latest_invoice_period": None,
                "latest_invoice_due_date": None,
                "latest_invoice_status": None,
                "pending_invoice_amount": None,
                "avg_invoice_amount": None,
                "water_price_per_m3": None,
                "invoice_history": [],
            }

        latest = self.documents[0]
        pending = round(
            sum(_to_float(d.get("PendingAmount")) for d in self.documents), 2
        )
        amounts = [
            _to_float(d.get("TotalAmount"))
            for d in self.documents
            if d.get("TotalAmount") is not None
        ]
        avg_amount = sum(amounts) / len(amounts) if amounts else None

        return {
            "latest_invoice_amount": _to_float(latest.get("TotalAmount"), None),
            "latest_invoice_period": latest.get("Period"),
            "latest_invoice_due_date": _parse_datetime(latest.get("DueDate")),
            "latest_invoice_status": latest.get("Status"),
            "pending_invoice_amount": pending,
            "avg_invoice_amount": round(avg_amount, 2) if avg_amount is not None else None,
            "water_price_per_m3": self._water_price(avg_amount),
            "invoice_history": self._history(),
        }

    def _history(self) -> list[dict[str, Any]]:
        """The last ``HISTORY_SIZE`` invoices, newest first, JSON-friendly."""
        history: list[dict[str, Any]] = []
        for doc in self.documents[: self.HISTORY_SIZE]:
            issue = _parse_datetime(doc.get("IssueDate"))
            due = _parse_datetime(doc.get("DueDate"))
            history.append(
                {
                    "period": doc.get("Period"),
                    "issue_date": issue.date().isoformat() if issue else None,
                    "due_date": due.date().isoformat() if due else None,
                    "amount": _to_float(doc.get("TotalAmount"), None),
                    "pending": _to_float(doc.get("PendingAmount"), None),
                    "status": doc.get("Status"),
                }
            )
        return history

    def _water_price(self, avg_amount: float | None) -> float | None:
        if not avg_amount or not self.avg_daily_liters or self.avg_daily_liters <= 0:
            return None
        billing_days = self._billing_period_days()
        m3 = self.avg_daily_liters * billing_days / 1000
        if m3 <= 0:
            return None
        return round(avg_amount / m3, 4)

    def _billing_period_days(self) -> int:
        """Estimate billing period length from gaps between invoice dates."""
        dates = [
            parsed
            for parsed in (_parse_datetime(d.get("IssueDate")) for d in self.documents)
            if parsed is not None
        ]
        if len(dates) < 2:
            return self._TYPICAL_BILLING_DAYS
        gaps = [(dates[i] - dates[i + 1]).days for i in range(len(dates) - 1)]
        return round(sum(gaps) / len(gaps)) or self._TYPICAL_BILLING_DAYS


def _to_float(value: Any, default: float | None = 0.0) -> Any:
    """Coerce an API value to float, falling back to ``default``.

    Aqualia returns explicit nulls (and occasionally empty strings) for
    amounts and readings; float(None) would otherwise raise mid-update.
    """
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_datetime(value: Any) -> datetime | None:
    """Parse an API datetime into an aware UTC datetime, or None if unusable."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _format_aqualia_datetime(value: datetime) -> str:
    value = value.astimezone(UTC)
    return value.isoformat().replace("+00:00", "Z")
