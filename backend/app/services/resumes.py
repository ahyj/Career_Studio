from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy.orm import Session
from app.models import Resume, ResumeVersion, ResumeItem
from app.schemas.common import ItemIn
def create_resume(db: Session, owner: str, title: str):
    r=Resume(owner_id=owner,title=title); v=ResumeVersion(resume_id=r.id,owner_id=owner,number=1,title=title); r.versions=[v]; db.add(r); db.commit(); db.refresh(r); return r
def get_resume(db, owner, rid): return db.query(Resume).filter_by(id=rid,owner_id=owner).first()
def save_items(db, owner, version, items: list[ItemIn]):
    if version.status == "confirmed": raise ValueError("confirmed_version_immutable")
    version.items.clear()
    for i in items: version.items.append(ResumeItem(owner_id=owner,item_type=i.item_type,data=i.data,position=i.position,visible=i.visible))
    version.revision += 1
    db.commit(); db.refresh(version); return version
def confirm(db, version):
    if version.status != "draft": raise ValueError("version_not_draft")
    if not any(i.visible for i in version.items): raise ValueError("resume_empty")
    version.status="confirmed"; version.confirmed_at=datetime.now(timezone.utc); db.commit(); return version
def restore(db, owner, source):
    latest=max((v.number for v in source.resume.versions),default=0); v=ResumeVersion(resume_id=source.resume_id,owner_id=owner,number=latest+1,title=source.title,restored_from_id=source.id); v.items=[ResumeItem(owner_id=owner,item_type=i.item_type,data=i.data.copy(),position=i.position,visible=i.visible) for i in source.items]; db.add(v); db.commit(); db.refresh(v); return v
