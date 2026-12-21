"""Packet projection, typed evidence, and explicitly framed HTTP responses."""

from collections import Counter
from hashlib import sha256
import http.server
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.parse import urlsplit

from compile_panel import journals
from local_meter import files
from positive_packets import answers, code, projection, rebuild, verify_ids, word
from protocol import FROZEN, PUBLISHED, XSD, count, names, policy, registered, schedule, typed
from peers_http import exchange


class Positive(unittest.TestCase):
    def test_orders_and_noninjective_rows(self):
        edges = sorted([(1, 2, 3), (1, 2, 4), (3, 5, 6), (4, 5, 6), (1, 7, 6), (1, 7, 3)])
        qs = [{"join": [1, [2, 5, 7]]}, {"intersect": [[5, 3, 2], [5, 4, 2]]},
              {"intersect": [[0, 1, 2], [0, 1, 7]]}, {"intersect": [[1, 1, 3], [1, 1, 4]]}]
        self.assertEqual(list(answers(qs, edges)), [[(3, 6), (4, 6)], [(1,)], [(3,)], [(2,)]])

    def test_real_id_tag_and_lexical_rank(self):
        data = b'<s> <p> "name"@en .\n'
        row = ((1 << 60) + 2, (1 << 60) + 1, 3 << 60)
        encoded = struct.pack("<QQQ", *row)
        manifest = dict(distinct=1, input_sha256=sha256(encoded).hexdigest())
        with TemporaryDirectory() as d:
            path = Path(d) / "x.nt"
            path.write_bytes(data)
            terms, rows = rebuild(path, manifest, sha256(data).hexdigest())
            self.assertEqual(rows, [row])
            self.assertEqual(word(terms, row[-1]), '"name"@en')
            with self.assertRaises(ValueError):
                word(terms, 1 << 60)
            with self.assertRaises(ValueError):
                rebuild(path, dict(manifest, distinct=2), sha256(data).hexdigest())
        s, p, o = row
        names_, q = projection(terms, {"intersect": [[1, s, o], [1, s, o]]})
        self.assertEqual((names_, q), (["x"], '<s> ?x "name"@en . <s> ?x "name"@en'))
        self.assertEqual(projection(terms, {"intersect": [[0, s, p], [0, s, p]]})[1],
                         "<s> <p> ?x . <s> <p> ?x")
        self.assertEqual(projection(terms, {"intersect": [[5, o, p], [5, o, p]]})[1],
                         '?x <p> "name"@en . ?x <p> "name"@en')
        with self.assertRaises(ValueError):
            code(2, b"_:b")

    def test_roll_and_scalar(self):
        expected = dict(rows=1, scalar=None, fold=261, sha256=sha256(struct.pack("<QQ", 2, 5)).hexdigest())
        verify_ids([(2, 5)], expected, False)
        with self.assertRaises(ValueError):
            verify_ids([(5, 2)], expected, False)
        verify_ids([(2, 5)], dict(rows=1, scalar="1", fold=128, sha256=sha256(struct.pack("<QQ", 1, 0)).hexdigest()), True)

    def test_ledger_inputs(self):
        self.assertEqual(names("compact"), names("expanded")[::-1])
        self.assertEqual(set(policy()["query"]), set(names("compact", "candidate")))
        sizes = []
        for scale in FROZEN:
            manifest, specs, _ = registered(scale)
            slots = list(schedule(specs))
            self.assertEqual(slots[:2], [("open", "id-000"), ("check", "graph")])
            self.assertEqual(Counter(k for _, k in slots[2:]), Counter({k: 4 for k in specs if k != "graph"}))
            self.assertEqual(journals(PUBLISHED / scale, manifest)["unconfirmed"], [])
            sizes.append(len(slots))
        self.assertEqual(sizes, [770, 474])

    def test_files(self):
        with TemporaryDirectory() as d:
            p = Path(d)
            (p / "one").write_bytes(b"1")
            (p / "two").hardlink_to(p / "one")
            self.assertEqual(files(p)["logical"], 1)


class Transport(unittest.TestCase):
    def test_count_is_a_term(self):
        spec = dict(scalar=True, label="n", typed=count(12))

        def check(datatype, value):
            cell = dict(type="literal", datatype=XSD + datatype, value=value)
            body = json.dumps(dict(head={"vars": ["n"]}, results={"bindings": [{"n": cell}]})).encode()
            return typed(body, spec, False)["status"]

        self.assertEqual(check("int", "12"), "count_representation")
        self.assertEqual(check("integer", "12"), "ok")
        self.assertEqual(check("int", "13"), "mismatch")
        self.assertEqual(check("integer", "+12"), "mismatch")
        self.assertEqual(typed(b'{"head":{}', spec, False)["status"], "invalid_answer")

    def test_framing(self):
        received = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(self.headers.get("Connection"))
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.send_header("Content-Type", "application/sparql-results+json")
                if self.path == "/short":
                    self.send_header("Content-Length", "4")
                if self.path == "/full":
                    self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                self.wfile.write(b"2\r\n{}\r\n0\r\n\r\n" if self.path == "/full" else b"{}")

            def log_message(self, *args):
                pass

        with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
            for path in ("close", "short", "full"):
                worker = threading.Thread(target=server.handle_request)
                worker.start()
                target = urlsplit(f"http://127.0.0.1:{server.server_port}/{path}")
                kwargs = {} if path == "close" else {"send_close": False}
                record, data = exchange(target, b"", False, **kwargs)
                worker.join()
                self.assertEqual((record["status"], data), ("complete", b"{}") if path == "full"
                                 else ("transport_error", None))
        self.assertEqual(received, ["close", None, None])


if __name__ == "__main__":
    unittest.main()
