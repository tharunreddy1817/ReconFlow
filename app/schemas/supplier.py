from pydantic import BaseModel, Field

class Supplier(BaseModel):
    supplier_id: str = Field(min_length=1)
    supplier_name: str = Field(min_length=1)
    email: str | None = None
    address: str | None = None