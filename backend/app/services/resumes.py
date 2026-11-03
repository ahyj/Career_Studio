from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy.orm import Session
from app.models import Resume, ResumeVersion, ResumeItem
from app.schemas.common import ItemIn
def create_resume(db: Session, owner: str, title: str):
    now_time = datetime.now(timezone.utc)
    r=Resume(owner_id=owner,title=title); v=ResumeVersion(resume_id=r.id,owner_id=owner,number=1,title=title,updated_at=now_time); r.versions=[v]; db.add(r); db.commit(); db.refresh(r); return r
def copy_resume(db: Session, owner: str, rid: str):
    """复制一份简历：取最新版本条目复制成新简历的 V1 草稿。

    为什么只复制最新版本而不复制全部历史：用户点「复制」通常是要一份可继续改的副本；
    把历史 confirmed 版本搬过去既占空间，又容易让新简历出现多个不可改版本。
    副本标题加「副本」后缀，用户可在列表里重命名。
    """
    source = get_resume(db, owner, rid)
    if source is None:
        raise ValueError("resume_not_found")
    latest = max(source.versions, key=lambda version: version.number)
    now_time = datetime.now(timezone.utc)
    title = f"{source.title} 副本"[:200]
    copy = Resume(owner_id=owner, title=title)
    version = ResumeVersion(resume_id=copy.id, owner_id=owner, number=1, title=title, status="draft", kind="master", updated_at=now_time)
    copy.versions = [version]
    version.items = [
        ResumeItem(owner_id=owner, item_type=item.item_type, data=item.data.copy(), position=item.position, visible=item.visible)
        for item in latest.items
    ]
    db.add(copy)
    db.commit()
    db.refresh(copy)
    return copy
def rename_resume(db: Session, owner: str, rid: str, title: str):
    """重命名简历：只改 Resume.title，不动任何版本内容/状态（列表与工作台都读这个字段）。"""
    resume = get_resume(db, owner, rid)
    if resume is None:
        raise ValueError("resume_not_found")
    clean = title.strip()
    if not clean:
        raise ValueError("resume_title_empty")
    resume.title = clean[:200]
    db.commit()
    db.refresh(resume)
    return resume
def get_resume(db, owner, rid):
    """读取未删除的简历；回收站对象对读取方等价于不存在。"""
    return db.query(Resume).filter(Resume.id == rid, Resume.owner_id == owner, Resume.deleted_at.is_(None)).first()
def active_resume_version(db, owner, vid):
    """读取“父简历未进回收站”的版本，父简历软删除后版本一律等价不存在。

    为什么在服务层统一判定：版本级读取/编辑/预览/派生创建都可能被直接 URL 绕过 UI，
    放在这里比每个路由各写一遍更难漏；错误码固定 version_not_found，不泄露存在性。
    """
    v = db.query(ResumeVersion).filter_by(id=vid, owner_id=owner).first()
    if v is None or v.resume.deleted_at is not None: raise ValueError("version_not_found")
    return v
def save_items(db, owner, version, revision: int, items: list[ItemIn]):
    """整体替换草稿条目，并用 revision 做乐观锁。

    为什么用 revision 而不是时间戳：时间戳受客户端时钟与序列化精度影响，同一毫秒内的
    两次保存无法区分；revision 是服务端单调递增的整数，比较结果确定，也便于审计“第几次编辑”。
    为什么冲突返回 409：请求本身格式合法，只是基于过期快照，属于并发冲突而非参数错误；
    客户端应提示“内容已在别处更新”，让用户重新加载后再决定，而不是当成校验失败重试。
    为什么整体替换：items 是编辑器里的完整快照，整体替换让保存结果只取决于本次请求，
    不会残留旧条目或产生半更新；代价是 draft 条目 ID 每次重建；AI/证据只引用 confirmed
    快照，不会在保存路径上取 ID。
    并发保护：条件 UPDATE 同时过滤 revision=期望值 与 status='draft'，两个并发保存只有一个
    能命中，已确认版本也不会被覆盖；rowcount=0 时回滚并重读状态，confirmed 返回
    confirmed_version_immutable，否则返回 revision_conflict。不能先读后比再写，否则仍会互相覆盖。
    """
    if version.status == "confirmed": raise ValueError("confirmed_version_immutable")
    # status 也放进条件：防止“确认”与“保存”并发时越过不可变校验（TOCTOU）。
    # updated_at 与 revision 一起在条件 UPDATE 里推进：同一事务内完成，避免列表页读到旧时间。
    updated = (db.query(ResumeVersion)
        .filter_by(id=version.id, owner_id=owner, revision=revision, status="draft")
        .update({ResumeVersion.revision: ResumeVersion.revision + 1, ResumeVersion.updated_at: datetime.now(timezone.utc)}, synchronize_session=False))
    if not updated:
        # 回滚让当前事务回到干净状态，再区分“并发改成了 confirmed”和“revision 过期”。
        db.rollback()
        current = db.query(ResumeVersion).filter_by(id=version.id, owner_id=owner).first()
        if current and current.status == "confirmed":
            raise ValueError("confirmed_version_immutable")
        raise ValueError("revision_conflict")
    version.items.clear()
    for i in items: version.items.append(ResumeItem(owner_id=owner,item_type=i.item_type,data=i.data,position=i.position,visible=i.visible))
    db.commit(); db.refresh(version); return version
def confirm(db, version):
    if version.status != "draft": raise ValueError("version_not_draft")
    if not any(i.visible for i in version.items): raise ValueError("resume_empty")
    version.status="confirmed"; version.confirmed_at=datetime.now(timezone.utc); version.updated_at=datetime.now(timezone.utc); db.commit(); return version
def restore(db, owner, source):
    latest=max((v.number for v in source.resume.versions),default=0); v=ResumeVersion(resume_id=source.resume_id,owner_id=owner,number=latest+1,title=source.title,restored_from_id=source.id,updated_at=datetime.now(timezone.utc)); v.items=[ResumeItem(owner_id=owner,item_type=i.item_type,data=i.data.copy(),position=i.position,visible=i.visible) for i in source.items]; db.add(v); db.commit(); db.refresh(v); return v
