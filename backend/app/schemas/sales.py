"""Sales as they are asked for and shown. Nothing about the buyer is taken or kept."""

from datetime import datetime

from app.schemas.auth import Input, Output
from app.schemas.catalogue import Code


class SaleCreate(Input):
    # No pharmacy: it is always the user's own organisation.
    unit_code: Code


class SaleChangeOut(Output):
    """The answer to a write."""

    unit_code: str
    # Whether that write is unsettled.
    pending: bool
    tx_id: str | None


class SaleOut(Output):
    unit_code: str
    medicine_code: str
    brand_name: str
    batch_no: str
    sold_at: datetime
    # The ledger has not confirmed this sale yet.
    pending: bool
