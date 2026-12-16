# coding=utf-8
"""ZIP 归档资源上限校验，防止高压缩比与超大成员造成解压炸弹。"""

MAX_ZIP_ENTRIES = 1000
MAX_ZIP_MEMBER_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
MAX_ZIP_TOTAL_UNCOMPRESSED_BYTES = 500 * 1024 * 1024
MAX_ZIP_COMPRESSION_RATIO = 100
MIN_ZIP_TOTAL_ALLOWANCE_BYTES = 50 * 1024 * 1024
MIN_ZIP_ENTRY_RATIO_CHECK_BYTES = 1024 * 1024


class ArchiveLimitError(ValueError):
    """归档超过允许的成员数、解压大小或压缩比。"""


def validate_zip_limits(
    archive,
    *,
    max_entries=MAX_ZIP_ENTRIES,
    max_member_bytes=MAX_ZIP_MEMBER_UNCOMPRESSED_BYTES,
    max_total_bytes=MAX_ZIP_TOTAL_UNCOMPRESSED_BYTES,
    max_ratio=MAX_ZIP_COMPRESSION_RATIO,
    min_total_allowance=MIN_ZIP_TOTAL_ALLOWANCE_BYTES,
    min_entry_ratio_check_bytes=MIN_ZIP_ENTRY_RATIO_CHECK_BYTES,
):
    infos = archive.infolist()
    if len(infos) > max_entries:
        raise ArchiveLimitError("Archive contains too many entries")
    total_uncompressed = 0
    total_compressed = 0
    for info in infos:
        if info.is_dir():
            continue
        size = int(info.file_size or 0)
        compressed = int(info.compress_size or 0)
        if size < 0 or compressed < 0:
            raise ArchiveLimitError("Archive contains invalid entry sizes")
        if info.flag_bits & 1:
            raise ArchiveLimitError("Encrypted archive entries are not supported")
        if size > max_member_bytes:
            raise ArchiveLimitError("Archive entry is too large after decompression")
        if size > min_entry_ratio_check_bytes and size > max(max_ratio * max(compressed, 1), min_entry_ratio_check_bytes):
            raise ArchiveLimitError("Archive entry has an excessive compression ratio")
        total_uncompressed += size
        total_compressed += compressed
        if total_uncompressed > max_total_bytes:
            raise ArchiveLimitError("Archive is too large after decompression")
    allowed_total = min(max_total_bytes, max(min_total_allowance, total_compressed * max_ratio))
    if total_uncompressed > allowed_total:
        raise ArchiveLimitError("Archive has an excessive compression ratio")
