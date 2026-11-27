"""对象存储抽象：默认落本地磁盘，预留 MinIO 实现。

上传接口只依赖 ObjectStore 的 save/read_bytes/delete/local_path，不直接操作文件系统，
后续切换 MinIO 时无需改动业务代码。
"""

from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path
from typing import Protocol

from app.core.config import settings


class ObjectStore(Protocol):
    """对象存储的最小接口。"""

    def save(self, key: str, data: bytes) -> str: ...

    def read_bytes(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None: ...

    def local_path(self, key: str) -> Path: ...


class LocalObjectStore:
    """把对象保存到项目 data/uploads 目录。"""

    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or settings.upload_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        relative = Path(key)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"非法的对象 key：{key}")
        target = (self.root / relative).resolve()
        if target != self.root and self.root not in target.parents:
            raise ValueError(f"非法的对象 key：{key}")
        return target

    def save(self, key: str, data: bytes) -> str:
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.with_name(target.name + ".uploading")
        with tmp_path.open("wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp_path, target)
        return key

    def delete(self, key: str) -> None:
        target = self._resolve(key)
        target.unlink(missing_ok=True)
        # 清掉空的文档目录，保留 uploads 根目录
        parent = target.parent
        while parent != self.root:
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent

    def read_bytes(self, key: str) -> bytes:
        return self._resolve(key).read_bytes()

    def local_path(self, key: str) -> Path:
        return self._resolve(key)


class MinIOObjectStore:
    """MinIO 实现（预留）。

    需要在环境中安装 minio 包并配置 MINIO_* 环境变量；当前未默认启用。
    """

    def __init__(self) -> None:
        try:
            from minio import Minio
        except ImportError as exc:  # pragma: no cover - 取决于部署环境
            raise RuntimeError(
                "当前 OBJECT_STORAGE=minio，但未安装 minio 依赖；"
                "请执行 pip install minio 或把 OBJECT_STORAGE 改为 local"
            ) from exc

        self.bucket = settings.minio_bucket
        self.client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)

    def save(self, key: str, data: bytes) -> str:
        self.client.put_object(
            self.bucket,
            key,
            BytesIO(data),
            length=len(data),
            content_type="application/octet-stream",
        )
        return key

    def read_bytes(self, key: str) -> bytes:
        response = self.client.get_object(self.bucket, key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    def delete(self, key: str) -> None:
        self.client.remove_object(self.bucket, key)

    def local_path(self, key: str) -> Path:
        raise RuntimeError("MinIO 对象没有本地路径，请先调用 read_bytes 再写入临时文件")


_object_store: ObjectStore | None = None


def get_object_store() -> ObjectStore:
    """按配置返回对象存储单例。"""

    global _object_store
    if _object_store is None:
        # 第一次调用才创建，之后一直复用同一个对象（单例）
        if settings.object_storage.strip().lower() == "minio":
            _object_store = MinIOObjectStore()  # MinIO 实现：上传、下载、删除文件走 MinIO
        else:
            _object_store = LocalObjectStore()  # 本地磁盘实现：文件存在服务器文件夹
    return _object_store


def reset_object_store() -> None:
    """测试用：清空单例。"""

    global _object_store
    _object_store = None
