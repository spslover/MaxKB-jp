"""Audit, repair and rebuild helpers for the PG metadata Milvus vector mirror."""

import json
import time
from typing import Dict, Iterable, List

from common.exception.app_exception import AppApiException
from common.utils.logger import maxkb_logger
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _
from knowledge.models import Embedding, Knowledge

AUDIT_BATCH_SIZE = 500
VECTOR_CONSISTENCY_CACHE_KEY = "maxkb:vector:consistency:summary"
VECTOR_CONSISTENCY_TIMESTAMP_CACHE_KEY = "maxkb:vector:consistency:audited_at"
VECTOR_CONSISTENCY_CACHE_TTL = 7 * 24 * 3600
_METADATA_FIELDS = ("document_id", "paragraph_id", "is_active", "source_id", "source_type")


def _require_milvus_store(store):
    if store is None:
        from common.config.embedding_config import VectorStore

        store = VectorStore.get_embedding_vector()
    if (
        not hasattr(store, "_has_collection")
        or not hasattr(store, "_query_records")
        or not hasattr(store, "_upsert_records")
        or not hasattr(store, "_list_ids")
        or not hasattr(store, "_delete_ids")
    ):
        raise AppApiException(400, _("Vector consistency tools require the Milvus vector store"))
    return store


def _parse_embedding(value):
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return None
    if not isinstance(value, (list, tuple)):
        return None
    try:
        return [float(item) for item in value]
    except (TypeError, ValueError):
        return None


def _metadata_matches(pg_row: Dict, milvus_row: Dict) -> bool:
    try:
        return (
            str(milvus_row.get("document_id") or "") == str(pg_row.get("document_id") or "")
            and str(milvus_row.get("paragraph_id") or "") == str(pg_row.get("paragraph_id") or "")
            and bool(milvus_row.get("is_active")) == bool(pg_row.get("is_active"))
            and str(milvus_row.get("source_id") or "") == str(pg_row.get("source_id") or "")
            and int(milvus_row.get("source_type")) == int(pg_row.get("source_type"))
        )
    except (TypeError, ValueError):
        return False


def _build_record(pg_row: Dict, embedding: List[float]) -> Dict:
    return {
        "id": str(pg_row["id"]),
        "embedding": embedding,
        "document_id": str(pg_row.get("document_id") or ""),
        "paragraph_id": str(pg_row.get("paragraph_id") or ""),
        "is_active": bool(pg_row.get("is_active", True)),
        "source_id": str(pg_row.get("source_id") or ""),
        "source_type": int(pg_row.get("source_type")),
    }


def _knowledge_ids(knowledge_ids: Iterable[str] | None) -> List[str]:
    if knowledge_ids:
        return sorted({str(kid) for kid in knowledge_ids})
    return sorted({str(kid) for kid in Embedding.objects.values_list("knowledge_id", flat=True).distinct()})


def _query_all_metadata(store, knowledge_id: str, ids: List[str]) -> Dict[str, Dict]:
    records = {}
    for start in range(0, len(ids), AUDIT_BATCH_SIZE):
        batch = ids[start : start + AUDIT_BATCH_SIZE]
        for record in store._query_records(knowledge_id, batch, list(_METADATA_FIELDS)):
            record_id = str(record.get("id"))
            if record_id:
                records[record_id] = record
    return records


def audit_milvus_consistency(knowledge_ids: Iterable[str] | None = None, store=None) -> Dict:
    store = _require_milvus_store(store)
    totals = {
        "pg_rows": 0,
        "milvus_rows": 0,
        "consistent": 0,
        "missing_in_milvus": 0,
        "metadata_mismatch": 0,
        "orphan_in_milvus": 0,
    }
    details = {}
    for knowledge_id in _knowledge_ids(knowledge_ids):
        rows = list(
            Embedding.objects.filter(knowledge_id=knowledge_id).values(
                "id",
                "document_id",
                "paragraph_id",
                "is_active",
                "source_id",
                "source_type",
            )
        )
        collection_exists = bool(store._has_collection(knowledge_id, raise_on_error=True))
        milvus_ids = set()
        if collection_exists:
            milvus_ids = {str(record_id) for record_id in store._list_ids(knowledge_id) if str(record_id)}
        info = {
            "pg_rows": len(rows),
            "milvus_rows": len(milvus_ids),
            "collection_exists": collection_exists,
            "consistent": 0,
            "missing_in_milvus": 0,
            "metadata_mismatch": 0,
            "orphan_in_milvus": 0,
            "missing_ids": [],
            "mismatch_ids": [],
            "orphan_ids": [],
        }
        pg_ids = {str(row["id"]) for row in rows}
        if rows:
            if info["collection_exists"]:
                ids = [str(row["id"]) for row in rows]
                milvus_records = _query_all_metadata(store, knowledge_id, ids)
            else:
                milvus_records = {}
            for row in rows:
                record = milvus_records.get(str(row["id"]))
                if record is None:
                    info["missing_ids"].append(str(row["id"]))
                    info["missing_in_milvus"] += 1
                elif not _metadata_matches(row, record):
                    info["mismatch_ids"].append(str(row["id"]))
                    info["metadata_mismatch"] += 1
                else:
                    info["consistent"] += 1
        orphan_ids = sorted(milvus_ids - pg_ids)
        info["orphan_ids"] = orphan_ids
        info["orphan_in_milvus"] = len(orphan_ids)
        details[knowledge_id] = info
        totals["pg_rows"] += info["pg_rows"]
        totals["milvus_rows"] += info["milvus_rows"]
        totals["consistent"] += info["consistent"]
        totals["missing_in_milvus"] += info["missing_in_milvus"]
        totals["metadata_mismatch"] += info["metadata_mismatch"]
        totals["orphan_in_milvus"] += info["orphan_in_milvus"]
    totals["inconsistent"] = (
        totals["missing_in_milvus"] + totals["metadata_mismatch"] + totals["orphan_in_milvus"]
    )
    try:
        cache.set(
            VECTOR_CONSISTENCY_CACHE_KEY,
            {
                "pg_rows": totals["pg_rows"],
                "milvus_rows": totals["milvus_rows"],
                "consistent": totals["consistent"],
                "missing_in_milvus": totals["missing_in_milvus"],
                "metadata_mismatch": totals["metadata_mismatch"],
                "orphan_in_milvus": totals["orphan_in_milvus"],
                "inconsistent": totals["inconsistent"],
            },
            timeout=VECTOR_CONSISTENCY_CACHE_TTL,
        )
        cache.set(VECTOR_CONSISTENCY_TIMESTAMP_CACHE_KEY, time.time(), timeout=VECTOR_CONSISTENCY_CACHE_TTL)
    except Exception as exc:
        maxkb_logger.warning("Failed to cache Milvus consistency summary: %s", exc)
    return {"knowledge": details, "totals": totals}


def repair_milvus_consistency(knowledge_ids: Iterable[str] | None = None, store=None) -> Dict:
    """Repair metadata mismatches and legacy missing rows that still carry a PG vector.

    Rows without any persisted vector cannot be recreated without an embedding model;
    they are returned in `unresolved` and remain visible to the caller/command.
    """
    store = _require_milvus_store(store)
    report = audit_milvus_consistency(knowledge_ids=knowledge_ids, store=store)
    repaired = {"metadata": 0, "missing": 0, "orphan": 0}
    unresolved = {}
    for knowledge_id, info in report["knowledge"].items():
        records = []
        mismatch_ids = info["mismatch_ids"]
        if mismatch_ids:
            rows_by_id = {
                str(row["id"]): row
                for row in Embedding.objects.filter(id__in=mismatch_ids).values(
                    "id", "document_id", "paragraph_id", "is_active", "source_id", "source_type"
                )
            }
            existing = {}
            for start in range(0, len(mismatch_ids), AUDIT_BATCH_SIZE):
                batch = mismatch_ids[start : start + AUDIT_BATCH_SIZE]
                for record in store._query_records(knowledge_id, batch, ["embedding"]):
                    existing[str(record.get("id"))] = _parse_embedding(record.get("embedding"))
            for embedding_id in mismatch_ids:
                row = rows_by_id.get(embedding_id)
                vector = existing.get(embedding_id)
                if row is None or not vector:
                    unresolved.setdefault(knowledge_id, []).append(embedding_id)
                    continue
                try:
                    records.append(_build_record(row, vector))
                    repaired["metadata"] += 1
                except (TypeError, ValueError):
                    unresolved.setdefault(knowledge_id, []).append(embedding_id)
        missing_ids = info["missing_ids"]
        if missing_ids:
            rows = {
                str(row["id"]): row
                for row in Embedding.objects.filter(id__in=missing_ids).values(
                    "id",
                    "document_id",
                    "paragraph_id",
                    "is_active",
                    "source_id",
                    "source_type",
                    "embedding",
                )
            }
            for embedding_id in missing_ids:
                row = rows.get(embedding_id)
                vector = _parse_embedding(row.get("embedding")) if row else None
                if row is None or not vector:
                    unresolved.setdefault(knowledge_id, []).append(embedding_id)
                    continue
                try:
                    records.append(_build_record(row, vector))
                    repaired["missing"] += 1
                except (TypeError, ValueError):
                    unresolved.setdefault(knowledge_id, []).append(embedding_id)
        orphan_ids = info.get("orphan_ids") or []
        if orphan_ids:
            store._delete_ids(knowledge_id, orphan_ids)
            repaired["orphan"] += len(orphan_ids)
        if records:
            store._upsert_records(knowledge_id, records)
    return {"repaired": repaired, "unresolved": unresolved, "audit": report}


def rebuild_milvus_knowledge(knowledge_id: str, embedding_model=None) -> str:
    """Drop and rebuild all embeddings/vectors for one knowledge base using its embedding model."""
    from common.event.listener_manage import ListenerManagement

    knowledge = Knowledge.objects.filter(id=knowledge_id).first()
    if knowledge is None:
        raise AppApiException(404, _("Knowledge does not exist"))
    if embedding_model is None:
        if knowledge.embedding_model_id is None:
            raise AppApiException(400, _("Knowledge has no embedding model configured"))
        from models_provider.tools import get_model_instance_by_model_workspace_id

        embedding_model = get_model_instance_by_model_workspace_id(
            str(knowledge.embedding_model_id), knowledge.workspace_id
        )
    maxkb_logger.info(f"Rebuilding Milvus vectors for knowledge ID: {knowledge.id}")
    ListenerManagement.embedding_by_knowledge(str(knowledge.id), embedding_model)
    return str(knowledge.id)
