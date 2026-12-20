"""Run with python3 bench/vldb/test_delimited_http.py."""
import hashlib
import json
import unittest
from unittest.mock import patch

from delimited_http import expected_wires
from http_cost import drain
from run_queries import canonical


def body(rows):
    return json.dumps({"head": {"vars": ["z", "a"]}, "results": {"bindings": rows}}).encode()


class DelimitedHTTP(unittest.TestCase):
    def test_oracle_preserves_header_order_row_order_and_duplicates(self):
        a = {"type": "uri", "value": "urn:a,é"}
        b = {"type": "uri", "value": "urn:二"}
        rows = [{"a": a, "z": b}, {"a": a, "z": b}, {"a": b, "z": a}]
        typed = canonical(body(rows), False)
        wires = expected_wires(body(rows), typed)
        csv = 'z,a\r\nurn:二,"urn:a,é"\r\nurn:二,"urn:a,é"\r\n"urn:a,é",urn:二\r\n'
        tsv = "?z\t?a\n<urn:二>\t<urn:a,é>\n<urn:二>\t<urn:a,é>\n<urn:a,é>\t<urn:二>\n"
        self.assertEqual(wires["text/csv"], hashlib.sha256(csv.encode()).hexdigest())
        self.assertEqual(wires["text/tab-separated-values"], hashlib.sha256(tsv.encode()).hexdigest())
        self.assertNotEqual(wires, expected_wires(body(rows[::-1]), typed))
        with self.assertRaisesRegex(RuntimeError, "typed answer mismatch"):
            expected_wires(body(rows[1:]), typed)

    def test_oracle_rejects_unbound_and_literal_cells(self):
        iri = {"type": "uri", "value": "urn:a"}
        for row in [{"z": iri}, {"z": iri, "a": {"type": "literal", "value": "urn:a"}}]:
            data = body([row])
            with self.assertRaisesRegex(RuntimeError, "fully bound IRI columns"):
                expected_wires(data, canonical(data, False))

    @patch("http_cost.http.client.HTTPConnection")
    def test_negotiated_type_is_checked_even_for_equal_bytes(self, connect):
        response = connect.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b"value\r\n"
        response.getheader.return_value = "text/csv; charset=utf-8"
        self.assertEqual(drain(111, b"query=...", media="text/csv")[1], b"value\r\n")
        self.assertEqual(connect.return_value.request.call_args[0][3]["Accept"], "text/csv")
        response.getheader.return_value = "text/tab-separated-values; charset=utf-8"
        with self.assertRaisesRegex(RuntimeError, "unexpected content type"):
            drain(111, b"query=...", media="text/csv")
        self.assertEqual(connect.return_value.close.call_count, 2)


if __name__ == "__main__":
    unittest.main()
