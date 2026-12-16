# coding=utf-8
"""Audit, repair or rebuild the Milvus vector mirror for knowledge bases."""

import json

from django.core.management.base import BaseCommand, CommandError

from knowledge.services.vector_consistency import (
    audit_milvus_consistency,
    rebuild_milvus_knowledge,
    repair_milvus_consistency,
)


class Command(BaseCommand):
    help = "Audit Milvus vectors against PostgreSQL metadata; repair metadata or rebuild collections."

    def add_arguments(self, parser):
        parser.add_argument(
            "--knowledge-id",
            action="append",
            dest="knowledge_ids",
            help="Knowledge UUID to process; repeat for multiple knowledge bases (default: all).",
        )
        parser.add_argument("--repair", action="store_true", help="Repair metadata mismatches and PG-vector fallbacks.")
        parser.add_argument(
            "--rebuild",
            action="store_true",
            help="Drop and rebuild vectors for the selected knowledge bases using their embedding model.",
        )
        parser.add_argument("--json", action="store_true", dest="as_json", help="Print machine-readable JSON.")
        parser.add_argument(
            "--fail-on-inconsistent",
            action="store_true",
            help="Exit with an error when inconsistencies remain (after repair when --repair is also set).",
        )

    def handle(self, *args, **options):
        knowledge_ids = options.get("knowledge_ids")
        if options["rebuild"] and not knowledge_ids:
            raise CommandError("--rebuild requires at least one --knowledge-id")
        if options["rebuild"]:
            for knowledge_id in knowledge_ids:
                rebuild_milvus_knowledge(knowledge_id)

        repaired = None
        if options["repair"]:
            repaired = repair_milvus_consistency(knowledge_ids=knowledge_ids)
        report = audit_milvus_consistency(knowledge_ids=knowledge_ids)
        totals = report["totals"]
        payload = {"audit": report, "repaired": repaired}
        if options["as_json"]:
            self.stdout.write(json.dumps(payload, ensure_ascii=False))
        else:
            self.stdout.write(
                f"pg_rows={totals['pg_rows']} consistent={totals['consistent']} "
                f"missing_in_milvus={totals['missing_in_milvus']} "
                f"metadata_mismatch={totals['metadata_mismatch']} "
                f"orphan_in_milvus={totals.get('orphan_in_milvus', 0)}"
            )
            if repaired is not None:
                self.stdout.write(f"repaired={json.dumps(repaired['repaired'], ensure_ascii=False)}")
                if repaired["unresolved"]:
                    self.stdout.write(f"unresolved={json.dumps(repaired['unresolved'], ensure_ascii=False)}")
        if options["fail_on_inconsistent"] and totals["inconsistent"] > 0:
            raise CommandError(f"Milvus inconsistencies detected: {totals['inconsistent']} row(s)")
