"""netsafe connects only to the address it checked (SEC-2). No network: DNS and
sockets are mocked, and IP literals resolve locally."""
from __future__ import annotations

import socket
import unittest
import urllib.error
from unittest import mock

import netsafe


def _gai(*answers):
    """getaddrinfo that returns the next answer on every call (DNS rebinding)."""
    seq = iter(answers)

    def fake(host, port, *a, **kw):
        ip = next(seq)
        fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(fam, socket.SOCK_STREAM, 6, "", (ip, port or 0))]
    return fake


class OpenPublic(unittest.TestCase):
    def _open(self, url, *answers):
        tried = []

        def fake_connect(addr, *a, **kw):
            tried.append(addr[0])
            raise ConnectionRefusedError("test: no network")
        with mock.patch.object(socket, "getaddrinfo", side_effect=_gai(*answers)), \
                mock.patch.object(socket, "create_connection", side_effect=fake_connect):
            with self.assertRaises(urllib.error.URLError):
                netsafe.open_public(url)
        return tried

    def test_rebinding_to_private_after_check_never_connects(self):
        for private in ("10.0.0.1", "127.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1"):
            tried = self._open("https://rebind.example/job", "93.184.216.34", private, private)
            self.assertNotIn(private, tried, private)

    def test_connects_to_the_checked_address(self):
        tried = self._open("http://example.com/job", "93.184.216.34", "93.184.216.34", "93.184.216.34")
        self.assertEqual(tried, ["93.184.216.34"])

    def test_redirects_are_capped(self):
        self.assertLessEqual(netsafe._CheckedRedirect.max_redirections, 5)

    def test_literal_non_public_addresses(self):
        for url in ("http://2130706433/", "http://0x7f000001/", "http://0.0.0.0/", "http://[::]/",
                    "http://[::ffff:127.0.0.1]/", "http://[::ffff:10.0.0.1]/", "http://169.254.169.254/",
                    "http://[fe80::1]/", "http://127.1/", "http://[fc00::1]/", "file:///etc/passwd",
                    "http://user@127.0.0.1/", "http://127.0.0.1.nip.io.invalid/"):
            self.assertFalse(netsafe.is_public_url(url), url)


if __name__ == "__main__":
    unittest.main()
