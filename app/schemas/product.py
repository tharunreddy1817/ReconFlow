from pydantic import BaseModel, Field

class Product(BaseModel):
    product_id : str = Field(min_length=1)
    sku : str = Field(min_length=1)
    product_name : str = Field(min_length=1)
    category : str | None = None
    unit_price_cents : int = Field(ge=0)
    unit_of_measure : str = "EA"