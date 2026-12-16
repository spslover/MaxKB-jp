"""Paragraph, paragraph-asset, problem and termbase models."""

import uuid_utils.compat as uuid
from common.mixins.app_model_mixin import AppModelMixin
from django.contrib.postgres.fields import ArrayField
from django.db import models

from .choices import AssetProcessStatus, ContentOrigin, LocalState, SyncState, default_status_meta, get_default_status
from .document import Document
from .knowledge import Knowledge


class Paragraph(AppModelMixin):
    """
    段落表
    """

    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    document = models.ForeignKey(Document, on_delete=models.DO_NOTHING, db_constraint=False)
    knowledge = models.ForeignKey(Knowledge, on_delete=models.DO_NOTHING)
    content = models.CharField(max_length=102400, verbose_name="段落内容")
    title = models.CharField(max_length=256, verbose_name="标题", default="", db_index=True)
    status = models.CharField(verbose_name="状态", max_length=20, default=get_default_status, db_index=True)
    status_meta = models.JSONField(verbose_name="状态数据", default=default_status_meta)
    hit_num = models.IntegerField(verbose_name="召回次数", default=0, db_index=True)
    last_hit_time = models.DateTimeField(verbose_name="最后一次召回时间", null=True, blank=True, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    position = models.IntegerField(verbose_name="段落顺序", default=0, db_index=True)
    chunks = ArrayField(verbose_name="块", base_field=models.CharField(), default=list)
    content_schema = models.JSONField(verbose_name="结构化内容", default=list)
    origin = models.CharField(
        verbose_name="内容来源",
        max_length=16,
        choices=ContentOrigin.choices,
        default=ContentOrigin.MANUAL,
        db_index=True,
    )
    source_key = models.CharField(verbose_name="远端稳定键", max_length=512, default="", db_index=True)
    source_hash = models.CharField(verbose_name="远端内容哈希", max_length=64, default="", db_index=True)
    source_snapshot = models.JSONField(verbose_name="上次同步快照", default=dict)
    source_updated_at = models.DateTimeField(verbose_name="远端更新时间", null=True, blank=True)
    local_state = models.CharField(
        verbose_name="本地状态", max_length=16, choices=LocalState.choices, default=LocalState.CLEAN, db_index=True
    )
    sync_state = models.CharField(
        verbose_name="同步状态", max_length=24, choices=SyncState.choices, default=SyncState.ACTIVE, db_index=True
    )
    anchor_paragraph = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        db_constraint=False,
        blank=True,
        null=True,
        related_name="anchored_paragraphs",
    )
    placement = models.CharField(verbose_name="相对锚点位置", max_length=8, default="after")

    class Meta:
        db_table = "paragraph"
        constraints = [
            models.UniqueConstraint(
                fields=["document", "source_key"],
                condition=~models.Q(source_key=""),
                name="uniq_document_paragraph_source_key",
            )
        ]


class ParagraphAsset(AppModelMixin):
    """段落内的图片等资产；资产属于文档生命周期，不是独立知识类型。"""

    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    knowledge = models.ForeignKey(Knowledge, on_delete=models.DO_NOTHING, db_constraint=False)
    document = models.ForeignKey(Document, on_delete=models.CASCADE, db_constraint=False, related_name="assets")
    paragraph = models.ForeignKey(Paragraph, on_delete=models.CASCADE, db_constraint=False, related_name="assets")
    file = models.ForeignKey("File", on_delete=models.DO_NOTHING, db_constraint=False, related_name="paragraph_assets")
    asset_type = models.CharField(verbose_name="资产类型", max_length=16, default="image", db_index=True)
    position = models.PositiveIntegerField(verbose_name="段落内位置", default=0)
    origin = models.CharField(
        verbose_name="内容来源", max_length=16, choices=ContentOrigin.choices, default=ContentOrigin.SYNCED
    )
    source_asset_key = models.CharField(verbose_name="远端资产稳定键", max_length=512, default="", db_index=True)
    source_hash = models.CharField(verbose_name="远端资产哈希", max_length=64, default="", db_index=True)
    caption = models.TextField(verbose_name="图片标题", default="")
    ocr_text = models.TextField(verbose_name="OCR 文本", default="")
    description = models.TextField(verbose_name="图片描述", default="")
    hit_num = models.IntegerField(verbose_name="召回次数", default=0, db_index=True)
    last_hit_time = models.DateTimeField(verbose_name="最后一次召回时间", null=True, blank=True, db_index=True)
    local_state = models.CharField(
        verbose_name="本地状态", max_length=16, choices=LocalState.choices, default=LocalState.CLEAN
    )
    sync_state = models.CharField(
        verbose_name="同步状态", max_length=24, choices=SyncState.choices, default=SyncState.ACTIVE
    )
    process_status = models.CharField(
        verbose_name="处理状态", max_length=16, choices=AssetProcessStatus.choices, default=AssetProcessStatus.PENDING
    )
    process_error = models.TextField(verbose_name="处理错误", default="")
    visual_strategy_hash = models.CharField(verbose_name="图片处理策略哈希", max_length=64, default="")
    meta = models.JSONField(verbose_name="元数据", default=dict)

    class Meta:
        db_table = "paragraph_asset"
        constraints = [
            models.UniqueConstraint(
                fields=["document", "source_asset_key"],
                condition=~models.Q(source_asset_key=""),
                name="uniq_document_asset_source_key",
            )
        ]


class Problem(AppModelMixin):
    """
    问题表
    """

    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    knowledge = models.ForeignKey(Knowledge, on_delete=models.DO_NOTHING, db_constraint=False)
    content = models.CharField(max_length=256, verbose_name="问题内容", db_index=True)
    hit_num = models.IntegerField(verbose_name="召回次数", default=0, db_index=True)
    last_hit_time = models.DateTimeField(verbose_name="最后一次召回时间", null=True, blank=True, db_index=True)

    class Meta:
        db_table = "problem"


class ProblemParagraphMapping(AppModelMixin):
    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    knowledge = models.ForeignKey(Knowledge, on_delete=models.DO_NOTHING, db_constraint=False)
    document = models.ForeignKey(Document, on_delete=models.DO_NOTHING, db_constraint=False)
    problem = models.ForeignKey(Problem, on_delete=models.DO_NOTHING, db_constraint=False)
    paragraph = models.ForeignKey(Paragraph, on_delete=models.DO_NOTHING, db_constraint=False)
    meta = models.JSONField(verbose_name="元数据", default=dict)

    class Meta:
        db_table = "problem_paragraph_mapping"


class Termbase(AppModelMixin):
    """
    术语表
    """

    id = models.UUIDField(primary_key=True, max_length=128, default=uuid.uuid7, editable=False, verbose_name="主键id")
    knowledge = models.ForeignKey(Knowledge, on_delete=models.DO_NOTHING, db_constraint=False)
    content = models.CharField(max_length=256, verbose_name="术语内容", db_index=True)

    class Meta:
        db_table = "termbase"
