"""Knowledge base core models, files and delete signal wiring."""

import io
import zipfile

import uuid_utils.compat as uuid
from common.db.sql_execute import select_one
from common.exception.app_exception import AppApiException
from common.mixins.app_model_mixin import AppModelMixin
from common.storage.seaweedfs import get_bucket, get_s3_client, is_seaweedfs_enabled
from common.utils.common import get_sha256_hash
from django.db import connections, models, transaction
from django.db.models import QuerySet
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils.translation import gettext_lazy as _
from models_provider.models import Model
from mptt.fields import TreeForeignKey
from mptt.models import MPTTModel
from users.models import User

from .choices import (  # noqa: F401
    AssetProcessStatus,
    ContentOrigin,
    DocumentResourceType,
    HitHandlingMethod,
    KnowledgeScope,
    KnowledgeSyncStatus,
    KnowledgeSyncTrigger,
    KnowledgeSyncType,
    KnowledgeType,
    LocalState,
    State,
    Status,
    SyncState,
    TaskType,
    default_external_service,
    default_status_meta,
    get_default_status,
)


class KnowledgeFolder(MPTTModel, AppModelMixin):
    id = models.CharField(primary_key=True, max_length=64, editable=False, verbose_name="主键id")
    name = models.CharField(max_length=64, verbose_name="文件夹名称", db_index=True)
    desc = models.CharField(max_length=200, null=True, blank=True, verbose_name="描述")
    user = models.ForeignKey(User, on_delete=models.SET_NULL, db_constraint=False, blank=True, null=True)
    workspace_id = models.CharField(max_length=64, verbose_name="工作空间id", default="default", db_index=True)
    parent = TreeForeignKey("self", on_delete=models.DO_NOTHING, null=True, blank=True, related_name="children")

    class Meta:
        db_table = "knowledge_folder"

    class MPTTMeta:
        order_insertion_by = ["name"]


class Knowledge(AppModelMixin):
    """
    知识库表
    """

    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    name = models.CharField(max_length=150, verbose_name="知识库名称", db_index=True)
    workspace_id = models.CharField(max_length=64, verbose_name="工作空间id", default="default", db_index=True)
    desc = models.CharField(max_length=256, verbose_name="描述")
    user = models.ForeignKey(User, on_delete=models.SET_NULL, db_constraint=False, blank=True, null=True)
    type = models.IntegerField(
        verbose_name="类型", choices=KnowledgeType.choices, default=KnowledgeType.BASE, db_index=True
    )
    scope = models.CharField(
        max_length=20,
        verbose_name="可用范围",
        choices=KnowledgeScope.choices,
        default=KnowledgeScope.WORKSPACE,
        db_index=True,
    )
    folder = models.ForeignKey(KnowledgeFolder, on_delete=models.DO_NOTHING, verbose_name="文件夹id", default="default")
    embedding_model = models.ForeignKey(Model, on_delete=models.SET_NULL, db_constraint=False, blank=True, null=True)
    file_size_limit = models.IntegerField(verbose_name="文件大小限制", default=100)
    file_count_limit = models.IntegerField(verbose_name="文件数量限制", default=50)
    external_service = models.JSONField(default=default_external_service, verbose_name="外部检索服务")
    meta = models.JSONField(verbose_name="元数据", default=dict)

    class Meta:
        db_table = "knowledge"


class KnowledgeSyncLog(AppModelMixin):
    """Execution history for manual and scheduled external knowledge synchronization."""

    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    knowledge = models.ForeignKey(
        Knowledge,
        on_delete=models.CASCADE,
        db_constraint=False,
        related_name="sync_logs",
        verbose_name="知识库",
    )
    workspace_id = models.CharField(max_length=64, verbose_name="工作空间id", db_index=True)
    sync_type = models.CharField(
        max_length=16,
        choices=KnowledgeSyncType.choices,
        default=KnowledgeSyncType.INCREMENTAL,
        verbose_name="同步方式",
    )
    trigger_type = models.CharField(
        max_length=16,
        choices=KnowledgeSyncTrigger.choices,
        default=KnowledgeSyncTrigger.MANUAL,
        verbose_name="触发方式",
    )
    status = models.CharField(
        max_length=16,
        choices=KnowledgeSyncStatus.choices,
        default=KnowledgeSyncStatus.RUNNING,
        db_index=True,
        verbose_name="同步状态",
    )
    total_count = models.PositiveIntegerField(default=0, verbose_name="文档总数")
    synced_count = models.PositiveIntegerField(default=0, verbose_name="已同步数")
    skipped_count = models.PositiveIntegerField(default=0, verbose_name="跳过数")
    deleted_count = models.PositiveIntegerField(default=0, verbose_name="删除数")
    failed_count = models.PositiveIntegerField(default=0, verbose_name="失败数")
    duration_ms = models.PositiveBigIntegerField(default=0, verbose_name="耗时毫秒")
    message = models.TextField(default="", blank=True, verbose_name="结果信息")

    class Meta:
        db_table = "knowledge_sync_log"
        ordering = ["-create_time"]
        indexes = [models.Index(fields=["knowledge", "-create_time"])]


class KnowledgeWorkflow(AppModelMixin):
    """
    知识库工作流表
    """

    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    knowledge = models.OneToOneField(
        Knowledge, on_delete=models.CASCADE, verbose_name="知识库", db_constraint=False, related_name="workflow"
    )
    workspace_id = models.CharField(max_length=64, verbose_name="工作空间id", default="default", db_index=True)
    work_flow = models.JSONField(verbose_name="工作流数据", default=dict)
    is_publish = models.BooleanField(verbose_name="是否发布", default=False, db_index=True)
    publish_time = models.DateTimeField(verbose_name="发布时间", null=True, blank=True)
    default_model_setting = models.JSONField(verbose_name="默认模型", default=dict)

    class Meta:
        db_table = "knowledge_workflow"


class KnowledgeWorkflowVersion(AppModelMixin):
    """
    知识库工作流版本表 - 记录工作流历史版本
    """

    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    knowledge = models.ForeignKey(Knowledge, on_delete=models.CASCADE, verbose_name="知识库", db_constraint=False)
    workspace_id = models.CharField(max_length=64, verbose_name="工作空间id", default="default", db_index=True)
    name = models.CharField(verbose_name="版本名称", max_length=128, default="")
    publish_desc = models.CharField(verbose_name="更新说明", max_length=1024, default="")
    work_flow = models.JSONField(verbose_name="工作流数据", default=dict)
    publish_user_id = models.UUIDField(verbose_name="发布者id", max_length=128, default=None, null=True)
    publish_user_name = models.CharField(verbose_name="发布者名称", max_length=128, default="")
    default_model_setting = models.JSONField(verbose_name="默认模型", default=dict)

    class Meta:
        db_table = "knowledge_workflow_version"


# Backwards-compatible re-exports: existing callers import every model from
# knowledge.models.knowledge while the implementations live in focused modules.
from .document import Document, DocumentTag, Tag  # noqa: E402,F401
from .embedding import Embedding, FileSourceType, SearchMode, SourceType, VectorField  # noqa: E402,F401
from .paragraph import Paragraph, ParagraphAsset, Problem, ProblemParagraphMapping, Termbase  # noqa: E402,F401


class File(AppModelMixin):
    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    file_name = models.CharField(max_length=256, verbose_name="文件名称", default="")
    file_size = models.IntegerField(verbose_name="文件大小", default=0)
    sha256_hash = models.CharField(verbose_name="文件sha256_hash标识", default="")
    source_type = models.CharField(
        verbose_name="资源类型",
        choices=FileSourceType,
        default=FileSourceType.TEMPORARY_120_MINUTE.value,
        db_index=True,
    )
    source_id = models.CharField(
        verbose_name="资源id", default=FileSourceType.TEMPORARY_120_MINUTE.value, db_index=True
    )
    loid = models.IntegerField(verbose_name="loid", null=True, blank=True)
    storage_type = models.CharField(max_length=16, default="pg", db_index=True)
    meta = models.JSONField(verbose_name="文件关联数据", default=dict)

    class Meta:
        db_table = "file"

    @property
    def oss_key(self):
        return self.meta.get("seaweedfs_key", f"files/{self.id}")

    def save(self, bytea=None, force_insert=False, force_update=False, using=None, update_fields=None):
        if bytea is None:
            raise ValueError("bytea参数不能为空")
        if not is_seaweedfs_enabled():
            raise AppApiException(500, _("OSS storage is not configured"))

        using = using or self._state.db or "default"
        sha256_hash = get_sha256_hash(bytea)
        # Legacy files/<file id> keys could be overwritten while other rows still referenced them.
        key_prefix = f"files/{sha256_hash}/"
        with transaction.atomic(using=using):
            files = QuerySet(File, using=using).select_for_update()
            previous = files.filter(pk=self.pk).first() if not self._state.adding else None
            existing = files.filter(
                storage_type="seaweedfs", sha256_hash=sha256_hash, meta__seaweedfs_key__startswith=key_prefix
            ).first()
            if existing:
                key = existing.oss_key
            else:
                # Give each new object its own key, including concurrent uploads of the same bytes.
                key = f"{key_prefix}{uuid.uuid7()}"
                get_s3_client().put_object(Bucket=get_bucket(), Key=key, Body=bytea)

            self.sha256_hash = sha256_hash
            self.storage_type = "seaweedfs"
            self.loid = None
            self.file_size = len(bytea)
            self.meta = {**self.meta, "seaweedfs_key": key}
            if "original_size" in self.meta:
                self.meta["original_size"] = self.file_size
            result = super().save(using=using)
            if previous and (previous.storage_type != "seaweedfs" or previous.oss_key != key):
                _release_file_storage(previous, using)
            return result

    def get_bytes(self):
        if self.storage_type == "seaweedfs":
            key = self.oss_key
            resp = get_s3_client().get_object(Bucket=get_bucket(), Key=key)
            return resp["Body"].read()

        buffer = io.BytesIO()
        for chunk in self.get_bytes_stream():
            buffer.write(chunk)
        data = buffer.getvalue()
        try:
            # 解压数据
            with zipfile.ZipFile(buffer) as zip_file:
                names = [name for name in zip_file.namelist() if not name.endswith("/")]
                if len(names) != 1:
                    return data
                # 用 zip 内实际存储的条目名，避免文件名不匹配
                name = names[0]
                return zip_file.read(name)
        except zipfile.BadZipFile:
            # 如果数据不是zip格式，直接返回原始数据
            return data

    def get_bytes_stream(self, start=0, end=None, chunk_size=64 * 1024):
        if self.storage_type == "seaweedfs":
            key = self.oss_key
            kwargs = {}
            byte_range = []
            if start:
                byte_range.append(f"bytes={start}-")
            if end is not None:
                byte_range = [f"bytes={start}-{end - 1}"]
            if byte_range:
                kwargs["Range"] = byte_range[0]
            resp = get_s3_client().get_object(Bucket=get_bucket(), Key=key, **kwargs)
            body = resp["Body"]
            while True:
                chunk = body.read(chunk_size)
                if not chunk:
                    break
                yield chunk
            return

        def _read_with_offset():
            offset = start
            while True:
                read_size = chunk_size
                if end is not None:
                    remaining = end - offset
                    if remaining <= 0:
                        break
                    read_size = min(chunk_size, remaining)
                result = select_one(
                    "SELECT lo_get(%s::oid, %s, %s) as chunk",
                    [self.loid, offset, read_size],
                )
                chunk = result["chunk"] if result else None
                if not chunk:
                    break
                yield chunk
                offset += len(chunk)
                if len(chunk) < chunk_size:
                    break

        yield from _read_with_offset()


def _unlink_unreferenced_pg_object(loid, using):
    shared = File.objects.using(using).filter(storage_type="pg", loid=loid).exists()
    if not shared:
        with connections[using].cursor() as cursor:
            # Multiple removed or replaced rows may refer to the same large object.
            cursor.execute("SELECT lo_unlink(oid) FROM pg_largeobject_metadata WHERE oid = %s", [loid])


@receiver(post_delete, sender=Paragraph)
def on_delete_paragraph(sender, instance, using, **kwargs):
    from knowledge.services.file_cleanup import delete_paragraph_files

    delete_paragraph_files(instance.id, using)


@receiver(post_delete, sender=File)
def on_delete_file(sender, instance, using, **kwargs):
    _release_file_storage(instance, using)


def _release_file_storage(instance, using):
    if instance.storage_type == "seaweedfs":
        from knowledge.services.file_cleanup import delete_file_object

        bucket = get_bucket()
        key = instance.oss_key
        file_id = instance.id
        transaction.on_commit(lambda: delete_file_object(bucket, key, file_id, using), using=using, robust=True)
    elif instance.loid is not None:
        # post_delete sees the complete batch removed; unlink remains in the same PG transaction.
        _unlink_unreferenced_pg_object(instance.loid, using)


class PublicFileAccess(AppModelMixin):
    """
    公共文件访问控制表
    记录哪些文件允许公开访问
    """

    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")

    source_type = models.CharField(
        max_length=20,
        choices=[
            ("FILE", "文件"),
            ("APPLICATION", "应用"),
            ("KNOWLEDGE", "知识库"),
        ],
        db_index=True,
        verbose_name="资源类型",
    )
    source_id = models.CharField(max_length=128, db_index=True, verbose_name="资源ID")

    class Meta:
        db_table = "public_file_access"
        indexes = [
            models.Index(fields=["source_type", "source_id"]),
        ]
