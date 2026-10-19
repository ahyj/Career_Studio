from datetime import datetime
from pydantic import BaseModel, ConfigDict
from .common import ItemIn
class ResumeCreate(BaseModel): title: str
class ItemOut(ItemIn): id: str
class VersionOut(BaseModel): model_config = ConfigDict(from_attributes=True); id: str; number: int; status: str; kind: str; title: str; items: list[ItemOut]
class ResumeOut(BaseModel): model_config = ConfigDict(from_attributes=True); id: str; title: str; versions: list[VersionOut]
