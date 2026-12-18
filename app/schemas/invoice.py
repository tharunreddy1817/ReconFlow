from pydantic import BaseModel, Field
from datetime import date
from typing import Literal

class InvoiceItem(BaseModel):
    invoice_item_id : str = Field(min_length=1)
    product_id : str | None = None
    description : str = Field(min_length=1)
    quantity_billed : int = Field(gt=0)
    unit_price_cents : int = Field(ge=0)
    unit_of_measure : str = "EA"
    line_total_cents : int = Field(ge=0)


class Invoice(BaseModel):
    invoice_id : str = Field(min_length=1)
    invoice_number : str = Field(min_length=1)
    po_id : str = Field(min_length=1)
    supplier_id : str = Field(min_length=1)
    invoice_date : date
    currency : Literal["USD"] = "USD"
    total_amount_cents : int = Field(ge=0)
    items : list[InvoiceItem] = Field(min_length=1)