"""Dependency-free checks. Run the CLI with --smoke for real process and socket coverage."""
import hashlib
import io
import json
import unittest
from unittest.mock import patch

import scan_http
import scan_oracle


class ScanHttp(unittest.TestCase):
    def test_short_final_read_and_truncation(self):
        prefix = b'{"head":{"vars":[]},"results":{"bindings":['
        # The closing delimiter straddles two reads.
        payload = b" " * ((1 << 20) - 2) + b"]}}"
        check = scan_http.full(io.BytesIO(payload), prefix)
        self.assertEqual(check["bytes"], len(prefix + payload))
        self.assertEqual(check["wire_sha256"], hashlib.sha256(prefix + payload).hexdigest())
        with self.assertRaisesRegex(RuntimeError, "truncated"):
            scan_http.full(io.BytesIO(payload[:-1]), prefix)

    def test_oracle_iri_literal_and_qualification_projection(self):
        s = b"<urn:s>"
        typed = b" ".join((s, scan_oracle.TYPE, scan_oracle.STUDENT)) + b" .\n"
        name = s + b' <urn:name> "A B" .\n'
        result = scan_oracle.answers(sorted([typed, name]))
        iri = {"type": "uri", "value": "urn:s"}
        bindings = {
            "q14": [{"X": iri}],
            "types": [{"s": iri, "o": {"type": "uri", "value": scan_oracle.STUDENT[1:-1].decode()}}],
        }
        bindings["all"] = [
            {"s": iri, "p": {"type": "uri", "value": scan_oracle.TYPE[1:-1].decode()}, "o": bindings["types"][0]["o"]},
            {"s": iri, "p": {"type": "uri", "value": "urn:name"}, "o": {"type": "literal", "value": "A B"}},
        ]
        for key, rows in bindings.items():
            body = json.dumps({"head": {"vars": list(rows[0])}, "results": {"bindings": rows}},
                              separators=(",", ":")).encode()
            self.assertEqual(result[key], (len(rows), len(body), hashlib.sha256(body).hexdigest()))
        for bad in [[typed, typed], [name, typed], [b"<s> <p> _:b .\n"]]:
            with self.assertRaises(ValueError):
                scan_oracle.answers(bad)

    def test_linux_stalled_rss_uses_current_resident_size(self):
        with patch.object(scan_http.sys, "platform", "linux"):
            with patch.object(scan_http.Path, "read_text", return_value="VmHWM: 1024 kB\nVmRSS: 412 kB\n"):
                self.assertEqual(scan_http.resident_kib(101), 412)
            with patch.object(scan_http.Path, "read_text", return_value="VmHWM: 1024 kB\n"):
                self.assertRaises(RuntimeError, scan_http.resident_kib, 101)


if __name__ == "__main__":
    unittest.main()
