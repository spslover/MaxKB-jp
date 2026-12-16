"""Orphan data audit and cleanup for soft-linked knowledge resources."""

from collections import defaultdict
from functools import reduce
from operator import or_

from django.db import transaction
from django.db.models import Q, TextField
from django.db.models.functions import Cast

from application.models import Application, ApplicationKnowledgeMapping
from knowledge.models import (
    Document,
    DocumentTag,
    Embedding,
    File,
    FileSourceType,
    Knowledge,
    KnowledgeSyncLog,
    KnowledgeWorkflow,
    KnowledgeWorkflowVersion,
    Paragraph,
    ParagraphAsset,
    Problem,
    ProblemParagraphMapping,
    SourceType,
    Tag,
    Termbase,
)
from knowledge.models.knowledge_action import KnowledgeAction
from tools.models import Tool

DELETE_ORDER = (
    "embeddings",
    "paragraph_assets",
    "problem_paragraph_mappings",
    "problems",
    "paragraphs",
    "document_tags",
    "tags",
    "documents",
    "application_knowledge_mappings",
    "termbases",
    "knowledge_actions",
    "knowledge_sync_logs",
    "knowledge_workflows",
    "knowledge_workflow_versions",
    "files",
)

CLEANUP_BATCH_SIZE = 1000


def _str_ids(model):
    return model.objects.annotate(_str_id=Cast("id", TextField())).values("_str_id")


def _combine(querysets):
    return reduce(or_, querysets)


def _source_types(*source_types):
    # Embedding.source_type is a CharField with IntegerChoices (stored as "0", "1", ...).
    return [str(source_type.value) for source_type in source_types]


def _orphan_querysets():
    knowledge_ids = Knowledge.objects.values("id")
    document_ids = Document.objects.values("id")
    paragraph_ids = Paragraph.objects.values("id")
    problem_ids = Problem.objects.values("id")
    file_ids = File.objects.values("id")
    tag_ids = Tag.objects.values("id")
    application_ids = Application.objects.values("id")

    embedding_issues = [
        Embedding.objects.exclude(knowledge_id__in=knowledge_ids),
        Embedding.objects.exclude(document_id__in=document_ids),
        Embedding.objects.exclude(paragraph_id__in=paragraph_ids),
        Embedding.objects.filter(source_type__in=_source_types(SourceType.PARAGRAPH, SourceType.TITLE)).exclude(
            source_id__in=_str_ids(Paragraph)
        ),
        Embedding.objects.filter(source_type__in=_source_types(SourceType.PROBLEM)).exclude(
            source_id__in=_str_ids(ProblemParagraphMapping)
        ),
        Embedding.objects.filter(source_type__in=_source_types(SourceType.IMAGE)).exclude(
            source_id__in=_str_ids(ParagraphAsset)
        ),
    ]
    asset_issues = [
        ParagraphAsset.objects.exclude(knowledge_id__in=knowledge_ids),
        ParagraphAsset.objects.exclude(document_id__in=document_ids),
        ParagraphAsset.objects.exclude(paragraph_id__in=paragraph_ids),
        ParagraphAsset.objects.exclude(file_id__in=file_ids),
    ]
    mapping_issues = [
        ProblemParagraphMapping.objects.exclude(knowledge_id__in=knowledge_ids),
        ProblemParagraphMapping.objects.exclude(document_id__in=document_ids),
        ProblemParagraphMapping.objects.exclude(paragraph_id__in=paragraph_ids),
        ProblemParagraphMapping.objects.exclude(problem_id__in=problem_ids),
    ]
    file_sources = (
        (FileSourceType.KNOWLEDGE, Knowledge),
        (FileSourceType.DOCUMENT, Document),
        (FileSourceType.PARAGRAPH, Paragraph),
        (FileSourceType.APPLICATION, Application),
        (FileSourceType.TOOL, Tool),
    )
    file_q = Q()
    for source_type, model in file_sources:
        file_q |= Q(source_type=source_type.value) & ~Q(source_id__in=_str_ids(model))
    file_issues = [
        File.objects.filter(source_type__in=[source_type.value for source_type, _ in file_sources]).filter(file_q)
    ]

    knowledge_scoped = (
        ("termbases", Termbase),
        ("knowledge_actions", KnowledgeAction),
        ("knowledge_sync_logs", KnowledgeSyncLog),
        ("knowledge_workflows", KnowledgeWorkflow),
        ("knowledge_workflow_versions", KnowledgeWorkflowVersion),
    )
    result = {
        "embeddings": _combine(embedding_issues),
        "paragraph_assets": _combine(asset_issues),
        "problem_paragraph_mappings": _combine(mapping_issues),
        "problems": Problem.objects.exclude(knowledge_id__in=knowledge_ids),
        "paragraphs": _combine(
            [
                Paragraph.objects.exclude(document_id__in=document_ids),
                Paragraph.objects.exclude(knowledge_id__in=knowledge_ids),
            ]
        ),
        "document_tags": _combine(
            [
                DocumentTag.objects.exclude(document_id__in=document_ids),
                DocumentTag.objects.exclude(tag_id__in=tag_ids),
            ]
        ),
        "tags": Tag.objects.exclude(knowledge_id__in=knowledge_ids),
        "documents": Document.objects.exclude(knowledge_id__in=knowledge_ids),
        "application_knowledge_mappings": _combine(
            [
                ApplicationKnowledgeMapping.objects.exclude(application_id__in=application_ids),
                ApplicationKnowledgeMapping.objects.exclude(knowledge_id__in=knowledge_ids),
            ]
        ),
        "files": _combine(file_issues),
    }
    for name, model in knowledge_scoped:
        result[name] = model.objects.exclude(knowledge_id__in=knowledge_ids)
    return result


_MODEL_BY_NAME = {
    "embeddings": Embedding,
    "paragraph_assets": ParagraphAsset,
    "problem_paragraph_mappings": ProblemParagraphMapping,
    "problems": Problem,
    "paragraphs": Paragraph,
    "document_tags": DocumentTag,
    "tags": Tag,
    "documents": Document,
    "application_knowledge_mappings": ApplicationKnowledgeMapping,
    "termbases": Termbase,
    "knowledge_actions": KnowledgeAction,
    "knowledge_sync_logs": KnowledgeSyncLog,
    "knowledge_workflows": KnowledgeWorkflow,
    "knowledge_workflow_versions": KnowledgeWorkflowVersion,
    "files": File,
}


def find_orphan_data() -> dict:
    """Return orphan row counts by category without modifying data."""
    return {name: queryset.count() for name, queryset in _orphan_querysets().items()}


def cleanup_orphan_data(max_passes: int = 5) -> dict:
    """Delete orphan rows in dependency order and return deleted counts by category."""
    deleted = defaultdict(int)
    for _ in range(max_passes):
        pass_deleted = 0
        with transaction.atomic():
            for name in DELETE_ORDER:
                model = _MODEL_BY_NAME[name]
                while True:
                    # Re-evaluate inside the transaction and lock the rows so rows repaired
                    # concurrently or already removed by cascade are never deleted.
                    ids = list(
                        _orphan_querysets()[name].select_for_update().values_list("pk", flat=True)[:CLEANUP_BATCH_SIZE]
                    )
                    if not ids:
                        break
                    _, per_model = model.objects.filter(pk__in=ids).delete()
                    deleted_count = per_model.get(model._meta.label, 0)
                    if deleted_count:
                        deleted[name] += deleted_count
                        pass_deleted += deleted_count
                    if len(ids) < CLEANUP_BATCH_SIZE or not deleted_count:
                        break
        if pass_deleted == 0:
            break
    return dict(deleted)
