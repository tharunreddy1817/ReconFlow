from pydantic import BaseModel, Field
from datetime import date
from typing import Literal

class PurchaseOrderItem(BaseModel):
    po_item_id : str = Field(min_length=1)
    product_id : str = Field(min_length=1)
    description: str = Field(min_length=1)
    quantity_ordered : int = Field(gt=0)
    unit_price_cents : int = Field(ge=0)
    unit_of_measure : str = "EA"
    line_total_cents : int = Field(ge=0)


class PurchaseOrder(BaseModel):
    po_id : str = Field(min_length=1)
    supplier_id : str = Field(min_length=1)
    order_date : date
    currency : Literal["USD"] = "USD"
    total_amount_cents : int = Field(ge=0)
    items : list[PurchaseOrderItem] = Field(min_length=1)



