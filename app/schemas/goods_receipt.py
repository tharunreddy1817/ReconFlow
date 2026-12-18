from pydantic import BaseModel, Field
from datetime import date

class GoodsReceiptItem(BaseModel):
    receipt_item_id : str = Field(min_length=1)
    product_id : str | None = None
    description : str = Field(min_length=1)
    quantity_received : int = Field(ge=0)
    unit_of_measure : str = "EA"

class GoodsReceipt(BaseModel):
    receipt_id : str = Field(min_length=1)
    po_id : str = Field(min_length=1)
    receipt_date : date
    items : list[GoodsReceiptItem] = Field(min_length=1)
