from pydantic import BaseModel, Field
class FileOut(BaseModel): id: str; filename: str; mime_type: str; size: int; sha256: str
class TextOut(BaseModel): file_id: str; status: str; text: str | None = None; error_code: str | None = None; kind: str = "native"; warnings: list | None = None
class TextUpdateIn(BaseModel): text: str = Field(min_length=1, max_length=200000)
