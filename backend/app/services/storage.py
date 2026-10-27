"""上传/渲染文件的磁盘路径解析。

为什么单独成模块：上传、提取、文档下载、回收站彻底删除、账号导出都要把
storage_key 解析成真实路径；逻辑只能有一份，否则某条路径漏掉穿越校验就会
把读写带出存储根目录（docs/02 §10.2）。
"""
from pathlib import Path

from app.core.config import settings


def storage_path(key: str) -> Path:
    """把存储键解析为绝对路径，并断言仍在 STORAGE_DIR 之下。

    为什么存储键随机：键不含用户输入，既杜绝路径穿越，也避免同名文件互相覆盖；
    数据库只存这个随机键，真实路径永不返回给客户端（docs/02 §10.2）。
    为什么写盘前还要 resolve 校验：这是纵深防御。即使键生成逻辑以后被改坏、
    历史数据被污染或存在指向目录外的符号链接，也必须在触碰磁盘前拦下，
    不能让任何读写越过存储根目录。
    """
    # 键必须是“单层文件名”：拒绝空键、. / ..、以及带路径分隔符的旧数据/恶意键，
    # 只靠 resolve 会把根目录或子目录也当作合法目标。
    if not key or key in {".", ".."} or "/" in key or "\\" in key:
        raise ValueError("storage_path_invalid_key")
    root = settings.storage_dir.resolve()
    path = (root / key).resolve()
    if not path.is_relative_to(root):
        raise ValueError("storage_path_outside_root")
    return path
