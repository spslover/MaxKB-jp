# coding=utf-8
"""Audit or clean orphan knowledge rows created across soft-linked (db_constraint=False) tables."""

import json

from django.core.management.base import BaseCommand, CommandError

from knowledge.services.orphan_data import cleanup_orphan_data, find_orphan_data


class Command(BaseCommand):
    help = "Audit orphan knowledge data; pass --delete to remove it."

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true", help="Delete detected orphan rows")
        parser.add_argument("--json", action="store_true", dest="as_json", help="Print machine-readable JSON")
        parser.add_argument(
            "--fail-on-orphans",
            action="store_true",
            help="Exit with an error when orphan rows are found (read-only audit mode)",
        )

    def handle(self, *args, **options):
        counts = find_orphan_data()
        total = sum(counts.values())
        deleted = cleanup_orphan_data() if options["delete"] else {}
        payload = {"orphans": counts, "total": total, "deleted": deleted if options["delete"] else None}
        if options["as_json"]:
            self.stdout.write(json.dumps(payload, ensure_ascii=False))
        else:
            for name, count in counts.items():
                if count:
                    self.stdout.write(f"{name}: {count}")
            self.stdout.write(f"total: {total}")
            if options["delete"]:
                self.stdout.write(f"deleted: {json.dumps(deleted, ensure_ascii=False)}")
        if options["fail_on_orphans"] and not options["delete"] and total > 0:
            raise CommandError(f"Orphan data detected: {total} row(s)")
