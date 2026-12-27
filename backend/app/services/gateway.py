"""Calls the gateway of one organisation and says what is known about the outcome.

LedgerRefused and LedgerUnavailable mean that nothing was written. CommitUnknown means that
nobody knows: the transaction may be on the ledger, or appear there later.
"""

import logging
from dataclasses import dataclass
from typing import Any

import httpx

log = logging.getLogger(__name__)

# The names of the containers in compose.yaml.
URLS = {
    "RegulatorMSP": "http://gateway-regulator:3000",
    "ManufacturerMSP": "http://gateway-manufacturer:3000",
    "DistributorMSP": "http://gateway-distributor:3000",
    "PharmacyMSP": "http://gateway-pharmacy:3000",
}
# The operations that only read (gateway/src/operations.ts). Any other is treated as a write,
# which is the careful choice.
READS = {
    "GetOrganisation",
    "GetBatch",
    "GetShipment",
    "GetRecall",
    "VerifyMedicine",
    "GetMedicineHistory",
}
# Longer than the gateway's own waits together: 3 s for a connection, 30 s to endorse, 10 s to
# send, 60 s to commit.
TIMEOUT = httpx.Timeout(120, connect=5)


@dataclass(frozen=True)
class GatewayResult:
    result: Any
    tx_id: str | None


class LedgerRefused(Exception):
    def __init__(self, code: str, message: str, tx_id: str | None = None) -> None:
        super().__init__(code)
        self.code, self.message, self.tx_id = code, message, tx_id


class LedgerUnavailable(Exception):
    pass


class CommitUnknown(Exception):
    def __init__(self, tx_id: str | None = None) -> None:
        super().__init__(tx_id)
        self.tx_id = tx_id


def is_id(value: Any) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 64


class GatewayClient:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        # trust_env=False: proxy settings are ignored. The gateways are inside our own network,
        # and a gateway token must never be sent to a web proxy. The client never retries.
        # No idle connection is used again: the gateway may just have closed it, and a write
        # sent on it would end as "unknown" for nothing.
        limits = httpx.Limits(max_connections=100, max_keepalive_connections=0)
        self.http = httpx.Client(
            transport=transport, trust_env=False, timeout=TIMEOUT, limits=limits
        )
        # The label keys read from the ledger, by MSP ID (services/verification.py).
        self.label_keys: dict[str, str] = {}

    def call(self, msp_id: str, token: str, operation: str, args: dict) -> GatewayResult:
        read = operation in READS
        status, body = self._ask(msp_id, token, "POST", f"operations/{operation}", read, args)
        tx_id = body.get("txId") if is_id(body.get("txId")) else None
        # A write that succeeded has a transaction ID.
        if status == 200 and "result" in body and (read or tx_id):
            return GatewayResult(body["result"], tx_id)
        log.warning("unclear answer from the gateway of %s: %s %s", msp_id, status, operation)
        if read:
            raise LedgerUnavailable
        raise CommitUnknown(tx_id if status == 504 else None)

    # Signing writes nothing to the ledger, so no outcome of these two can be unknown.

    def sign_labels(self, msp_id: str, token: str, labels: list[dict]) -> list[str]:
        """ "<payload>.<signature>" for each label, in the same order."""
        body = {"labels": labels}
        status, answer = self._ask(msp_id, token, "POST", "labels/sign", True, body)
        signed = answer.get("signed")
        if (
            status == 200
            and isinstance(signed, list)
            and len(signed) == len(labels)
            and all(isinstance(each, str) for each in signed)
        ):
            return signed
        log.warning("unclear answer from the gateway of %s: %s labels/sign", msp_id, status)
        raise LedgerUnavailable

    def label_key(self, msp_id: str, token: str) -> str:
        """The public half of the gateway's label key, as PEM."""
        status, answer = self._ask(msp_id, token, "GET", "labels/key", True)
        if status == 200 and isinstance(answer.get("publicKey"), str):
            return answer["publicKey"]
        log.warning("unclear answer from the gateway of %s: %s labels/key", msp_id, status)
        raise LedgerUnavailable

    def _ask(
        self,
        msp_id: str,
        token: str,
        method: str,
        path: str,
        read: bool,
        content: dict | None = None,
    ) -> tuple[int, dict]:
        """Sends one request and raises for a refusal or an outage. Returns the rest to the
        caller to judge: the status and the body."""
        # Every "from None": the causes can quote the request or the gateway's answer.
        url = URLS.get(msp_id)
        if url is None:
            # Refused, not a crash, so that the caller does not leave a PENDING row behind.
            log.error("there is no gateway for %s", msp_id)
            raise LedgerRefused("GATEWAY_ERROR", "the ledger could not be used")
        try:
            response = self.http.request(
                method,
                f"{url}/{path}",
                json=content,
                headers={"Authorization": f"Bearer {token}"},
            )
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as error:
            # No connection, so nothing was sent.
            log.warning("gateway of %s not reached: %s", msp_id, type(error).__name__)
            raise LedgerUnavailable from None
        except httpx.HTTPError as error:
            log.warning("no answer from the gateway of %s: %s", msp_id, type(error).__name__)
            raise (LedgerUnavailable() if read else CommitUnknown()) from None

        try:
            body = response.json()
        except ValueError:
            body = None
        body = body if isinstance(body, dict) else {}
        status, code, message = response.status_code, body.get("code"), body.get("message")

        # Our token or our address is wrong. The user learns nothing about it.
        if status == 401 or code in ("WRONG_ORGANISATION", "UNKNOWN_OPERATION"):
            reason = code if is_id(code) else "no code"
            log.error("gateway of %s refused the API itself: %s %s", msp_id, status, reason)
            raise LedgerRefused("GATEWAY_ERROR", "the ledger could not be used")
        if 400 <= status < 500 and is_id(code) and len(code) <= 48 and isinstance(message, str):
            # Fabric recorded a rejected transaction, so its ID can be looked up there.
            tx_id = body.get("txId") if is_id(body.get("txId")) else None
            raise LedgerRefused(code, message, tx_id if code == "COMMIT_FAILED" else None)
        if status == 503 and code == "LEDGER_UNAVAILABLE":
            raise LedgerUnavailable
        return status, body
