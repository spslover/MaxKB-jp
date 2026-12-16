"""Document and document-tag models."""

import uuid_utils.compat as uuid
from common.mixins.app_model_mixin import AppModelMixin
from django.db import models
from users.models import User

from .choices import (
    DocumentResourceType,
    HitHandlingMethod,
    KnowledgeType,
    default_status_meta,
    get_default_status,
)
from .knowledge import Knowledge


class Document(AppModelMixin):
    """
    文档表
    """

    NAME_MAX_LENGTH = 256

    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    knowledge = models.ForeignKey(Knowledge, on_delete=models.DO_NOTHING, verbose_name="知识库id")
    name = models.CharField(max_length=NAME_MAX_LENGTH, verbose_name="文档名称", db_index=True)
    char_length = models.IntegerField(verbose_name="文档字符数 冗余字段")
    status = models.CharField(verbose_name="状态", max_length=20, default=get_default_status, db_index=True)
    status_meta = models.JSONField(verbose_name="状态统计数据", default=default_status_meta)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, db_constraint=False, blank=True, null=True)
    is_active = models.BooleanField(default=True, db_index=True)
    type = models.IntegerField(
        verbose_name="类型", choices=KnowledgeType.choices, default=KnowledgeType.BASE, db_index=True
    )
    resource_type = models.CharField(
        verbose_name="资源类型",
        max_length=16,
        choices=DocumentResourceType.choices,
        default=DocumentResourceType.DOCUMENT,
        db_index=True,
    )
    hit_handling_method = models.CharField(
        verbose_name="命中处理方式",
        max_length=20,
        choices=HitHandlingMethod.choices,
        default=HitHandlingMethod.optimization,
    )
    directly_return_similarity = models.FloatField(verbose_name="直接回答相似度", default=0.9)
    hit_num = models.IntegerField(verbose_name="召回次数", default=0, db_index=True)
    last_hit_time = models.DateTimeField(verbose_name="最后一次召回时间", null=True, blank=True, db_index=True)

    # 导入/同步策略必须跟随文档保存，后续同步使用同一份策略，避免重新分段造成全量抖动。
    doc_strategy = models.JSONField(verbose_name="文档处理策略", default=dict)
    source_hash = models.CharField(verbose_name="远端文档内容哈希", max_length=64, default="", db_index=True)
    split_strategy_hash = models.CharField(verbose_name="分段策略哈希", max_length=64, default="")
    visual_strategy_hash = models.CharField(verbose_name="图片处理策略哈希", max_length=64, default="")
    index_strategy_hash = models.CharField(verbose_name="索引增强策略哈希", max_length=64, default="")
    sync_version = models.PositiveIntegerField(verbose_name="同步版本", default=0)
    last_sync_time = models.DateTimeField(verbose_name="最后同步时间", null=True, blank=True, db_index=True)

    meta = models.JSONField(verbose_name="元数据", default=dict)

    class Meta:
        db_table = "document"


class Tag(AppModelMixin):
    """
    标签表 - 存储标签的key-value定义
    """

    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    knowledge = models.ForeignKey(Knowledge, on_delete=models.DO_NOTHING, verbose_name="知识库", db_constraint=False)
    key = models.CharField(max_length=64, verbose_name="标签键", db_index=True)
    value = models.CharField(max_length=128, verbose_name="标签值", db_index=True)

    class Meta:
        db_table = "tag"
        unique_together = [["knowledge", "key", "value"]]  # 在同一知识库内key-value组合唯一
        indexes = [
            models.Index(fields=["knowledge", "key"]),
        ]


class DocumentTag(AppModelMixin):
    """
    文档标签关联表
    """

    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    document = models.ForeignKey(Document, on_delete=models.DO_NOTHING, verbose_name="文档", db_constraint=False)
    tag = models.ForeignKey(Tag, on_delete=models.DO_NOTHING, verbose_name="标签", db_constraint=False)

    class Meta:
        db_table = "document_tag"
        unique_together = [["document", "tag"]]  # 文档和标签的组合唯一
