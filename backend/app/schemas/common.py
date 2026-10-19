from pydantic import BaseModel, ConfigDict
class ErrorResponse(BaseModel): code: str; message: str; details: dict | None = None
class ItemIn(BaseModel): model_config = ConfigDict(extra="forbid"); item_type: str; data: dict; position: int = 0; visible: bool = True
