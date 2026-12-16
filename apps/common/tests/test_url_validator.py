import socket
import unittest
from unittest.mock import patch

from common.utils.url_validator import is_safe_outbound_url


def addr_info(ip):
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    sockaddr = (ip, 443, 0, 0) if family == socket.AF_INET6 else (ip, 443)
    return [(family, socket.SOCK_STREAM, 6, "", sockaddr)]


class SafeOutboundUrlTests(unittest.TestCase):
    def test_allows_public_and_private_model_endpoints(self):
        for host, ip in (("api.example.com", "93.184.216.34"), ("localhost", "127.0.0.1"), ("vllm.internal", "10.0.0.8")):
            with self.subTest(host=host), patch("common.utils.url_validator.socket.getaddrinfo", return_value=addr_info(ip)):
                self.assertTrue(is_safe_outbound_url(f"https://{host}/v1"))

    def test_rejects_cloud_metadata_and_link_local_targets(self):
        targets = (
            ("169.254.169.254", "http://169.254.169.254/latest/meta-data", "169.254.169.254"),
            ("metadata.google.internal", "http://metadata.google.internal/computeMetadata/v1", "169.254.169.254"),
            ("100.100.100.200", "http://100.100.100.200/latest/meta-data", "100.100.100.200"),
            ("fd00:ec2::254", "http://[fd00:ec2::254]/latest/meta-data", "fd00:ec2::254"),
            ("0.0.0.0", "http://0.0.0.0/", "0.0.0.0"),
        )
        for name, url, ip in targets:
            with self.subTest(name=name), patch("common.utils.url_validator.socket.getaddrinfo", return_value=addr_info(ip)):
                self.assertFalse(is_safe_outbound_url(url))

    def test_rejects_unsafe_schemes_userinfo_and_unresolvable_hosts(self):
        self.assertFalse(is_safe_outbound_url("file:///etc/passwd"))
        self.assertFalse(is_safe_outbound_url("ftp://api.example.com/v1"))
        self.assertFalse(is_safe_outbound_url("https://user:pass@api.example.com/v1"))
        self.assertFalse(is_safe_outbound_url(""))
        with patch("common.utils.url_validator.socket.getaddrinfo", side_effect=socket.gaierror):
            self.assertFalse(is_safe_outbound_url("https://unresolvable.example.com/v1"))
