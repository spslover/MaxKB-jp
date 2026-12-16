import io
import zipfile
from types import SimpleNamespace
from unittest import TestCase

from common.utils.archive import ArchiveLimitError, validate_zip_limits


def zip_info(size=10, compressed=10, *, directory=False, flag_bits=0):
    return SimpleNamespace(
        is_dir=lambda: directory,
        file_size=size,
        compress_size=compressed,
        flag_bits=flag_bits,
    )


class FakeArchive:
    def __init__(self, infos):
        self._infos = infos

    def infolist(self):
        return self._infos


class ValidateZipLimitsTests(TestCase):
    def test_accepts_normal_archive(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("dir/", "")
            archive.writestr("dir/hello.txt", "hello world")
        buffer.seek(0)
        with zipfile.ZipFile(buffer) as archive:
            validate_zip_limits(archive)

    def test_rejects_too_many_entries(self):
        archive = FakeArchive([zip_info() for _ in range(3)])
        with self.assertRaises(ArchiveLimitError):
            validate_zip_limits(archive, max_entries=2)

    def test_rejects_oversized_member(self):
        archive = FakeArchive([zip_info(size=101, compressed=101)])
        with self.assertRaises(ArchiveLimitError):
            validate_zip_limits(archive, max_member_bytes=100)

    def test_rejects_encrypted_entry(self):
        archive = FakeArchive([zip_info(flag_bits=1)])
        with self.assertRaises(ArchiveLimitError):
            validate_zip_limits(archive)

    def test_rejects_negative_sizes(self):
        archive = FakeArchive([zip_info(size=-1, compressed=0)])
        with self.assertRaises(ArchiveLimitError):
            validate_zip_limits(archive)

    def test_rejects_high_single_entry_compression_ratio(self):
        archive = FakeArchive([zip_info(size=5 * 1024 * 1024, compressed=1000)])
        with self.assertRaises(ArchiveLimitError):
            validate_zip_limits(archive)

    def test_rejects_excessive_total_compression_ratio(self):
        entries = [zip_info(size=1024 * 1024, compressed=1024) for _ in range(60)]
        archive = FakeArchive(entries)
        with self.assertRaises(ArchiveLimitError):
            validate_zip_limits(archive)

    def test_rejects_excessive_total_uncompressed_size(self):
        entries = [
            zip_info(size=200 * 1024 * 1024, compressed=200 * 1024 * 1024) for _ in range(3)
        ]
        archive = FakeArchive(entries)
        with self.assertRaises(ArchiveLimitError):
            validate_zip_limits(archive)
