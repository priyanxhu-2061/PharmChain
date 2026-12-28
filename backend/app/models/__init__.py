"""The tables. Import them from here, so that Base.metadata always knows all of them."""

from app.models.audit import AuditLog
from app.models.base import Base
from app.models.catalogue import Medicine, MedicineBatch
from app.models.consumer import Redemption, ScanRecord
from app.models.ledger import BlockchainTransaction
from app.models.organisation import Organisation, Role, User
from app.models.recalls import Recall
from app.models.review import Investigation, SuspiciousActivity
from app.models.trade import Sale, Shipment, ShipmentItem
from app.models.units import MedicineUnit, PepperVersion, ScratchVerifier, UnitGroup

__all__ = [
    "AuditLog",
    "Base",
    "BlockchainTransaction",
    "Investigation",
    "Medicine",
    "MedicineBatch",
    "MedicineUnit",
    "Organisation",
    "PepperVersion",
    "Recall",
    "Redemption",
    "Role",
    "Sale",
    "ScanRecord",
    "ScratchVerifier",
    "Shipment",
    "ShipmentItem",
    "SuspiciousActivity",
    "UnitGroup",
    "User",
]
