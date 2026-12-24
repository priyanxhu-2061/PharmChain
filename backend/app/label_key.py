"""Records the manufacturer's label key on the ledger, once: python -m app.label_key

app.sh runs it after every start. Labels are checked with the public key on the ledger, which takes
one key and never changes it. So a gateway with another key could only make labels that fail every
check, and this command then asks for the original file.

It ends with 0 if the key is on the ledger, and also, with a warning, if the manufacturer may not
record it because it is not approved.
"""

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from sqlalchemy.orm import Session

from app.core import security
from app.core.db import get_engine
from app.models import AuditLog
from app.services import ledger
from app.services.gateway import CommitUnknown, GatewayClient, LedgerRefused, LedgerUnavailable

MSP_ID, ROLE = "ManufacturerMSP", "MANUFACTURER"
# Exit codes.
NOT_DONE = 1  # nobody knows yet, or something is not running: "up" can be run again
OTHER_KEY = 3  # the ledger has another key: running it again does not help


def token() -> str:
    # No user is signed in. Made just before each call, because it is short-lived.
    return security.create_gateway_token("service:label-key", MSP_ID, ROLE)


def same_key(first: str, second: str) -> bool:
    # The keys and not the text, whose line endings may differ, as in gateway/src/labels.ts.
    try:
        return load_pem_public_key(first.encode()) == load_pem_public_key(second.encode())
    except (ValueError, UnsupportedAlgorithm):
        return False


def judge(gateway: GatewayClient, mine: str, on_ledger: str) -> int | None:
    """Reads the ledger. Returns the exit code, or None if the key can still be recorded."""
    record = gateway.call(MSP_ID, token(), "GetOrganisation", {"mspId": MSP_ID}).result
    if record["labelPublicKey"]:
        if same_key(record["labelPublicKey"], mine):
            print(on_ledger)
            return 0
        print(
            "The ledger holds another label key for the manufacturer, and it cannot be changed. "
            "Restore the original secrets/label-private.pem."
        )
        return OTHER_KEY
    if record["status"] != "APPROVED":
        print(
            f"WARNING: the manufacturer is {record['status']}, so its label key is not recorded "
            "and no units can be registered. Once it is approved, run up again."
        )
        return 0
    return None


def record_key(session: Session, gateway: GatewayClient) -> int:
    mine = gateway.label_key(MSP_ID, token())
    done = judge(gateway, mine, "The label key is already on the ledger.")
    if done is not None:
        return done
    # Before the call, as in services/ledger.py: the attempt is known, whatever happens to it.
    session.add(
        AuditLog(action="label_key.record", entity_type=ledger.ORGANISATION, entity_id=MSP_ID)
    )
    session.commit()
    problem = "nobody knows yet whether it was"
    try:
        gateway.call(MSP_ID, token(), "SetLabelKey", {"labelPublicKey": mine})
        print("The label key is now on the ledger.")
        return 0
    except CommitUnknown:
        pass
    except LedgerRefused as refused:
        # Another run may have been first, or the manufacturer was suspended just now.
        problem = f"the ledger answered {refused.code}"
    # The ledger decides. The key is not sent again here: the first may still be committed.
    done = judge(gateway, mine, "The label key is now on the ledger.")
    if done is None:
        print(f"The label key is not recorded: {problem}. Wait a minute, then run up again.")
        return NOT_DONE
    return done


def main() -> int:
    try:
        with Session(get_engine()) as session:
            return record_key(session, GatewayClient())
    except LedgerUnavailable:
        print("The label key is not settled: the ledger could not be reached. Run up again.")
    except LedgerRefused as refused:
        print(f"The label key is not settled: the gateway answered {refused.code}.")
    return NOT_DONE


if __name__ == "__main__":
    raise SystemExit(main())
