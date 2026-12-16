# coding=utf-8
"""
@project: MaxKB
@Author：虎虎
@file： url_validator.py
@date：2025/7/27
@desc: Shared URL validation utilities to prevent SSRF (CWE-918)
"""
import ipaddress
import socket
from urllib.parse import urlparse

# Allowlist for template/tool/knowledge download asset URLs
ALLOWED_DOWNLOAD_HOSTS = {"apps-assets.fit2cloud.com"}

# Allowlist for download-callback notification URLs
ALLOWED_CALLBACK_HOSTS = {"apps.fit2cloud.com"}


def validate_trusted_url(url, allowed_hosts):
    """Return True only if *url* is a safe HTTPS URL whose hostname is an
    exact (case-insensitive) match against *allowed_hosts*.

    Rejects:
    - Non-string or empty values.
    - Non-HTTPS schemes.
    - URLs containing userinfo (user:pass@host).
    - URLs with an explicit port number.
    - Hostnames not present in *allowed_hosts*.
    """
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url)
    except (ValueError, TypeError):
        return False
    if parsed.scheme != "https":
        return False
    if parsed.username or parsed.password:
        return False
    if parsed.port is not None:
        return False
    hostname = (parsed.hostname or "").lower()
    return hostname in allowed_hosts


# 云厂商元数据服务域名/IP：服务端访问任意用户填写的模型 API 地址时必须拒绝
BLOCKED_OUTBOUND_HOSTS = {
    "metadata",
    "metadata.google.internal",
    "metadata.goog",
    "metadata.azure.com",
    "instance-data",
    "instance-data.ec2.internal",
}
_BLOCKED_OUTBOUND_ADDRESSES = {
    ipaddress.ip_address("100.100.100.200"),
    ipaddress.ip_address("fd00:ec2::254"),
}
_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")


def is_safe_outbound_url(url):
    """校验服务端主动请求的 http(s) 地址是否安全（CWE-918）。

    允许回环与私有网段，因为 MaxKB 需要访问本机/内网部署的模型服务；
    拒绝非法协议、带 userinfo 的地址、链路本地/云元数据目标与无法解析的主机。
    调用方仍应在请求时关闭自动重定向，避免重定向绕过校验。
    """
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urlparse(url)
    except (ValueError, TypeError):
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    if parsed.username or parsed.password:
        return False
    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname or hostname in BLOCKED_OUTBOUND_HOSTS:
        return False
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        addr_infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except (ValueError, UnicodeError, OSError):
        return False
    if not addr_infos:
        return False
    for _, _, _, _, sockaddr in addr_infos:
        try:
            address = ipaddress.ip_address(sockaddr[0])
        except ValueError:
            return False
        if (
            address.is_link_local
            or address.is_unspecified
            or address.is_multicast
            or address.is_reserved
            or address in _BLOCKED_OUTBOUND_ADDRESSES
            or (address.version == 4 and address in _CGNAT_NETWORK)
        ):
            return False
    return True
