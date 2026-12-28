"""Synthetic wire-only workers. No real graph, answer oracle, or performance evidence."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pso_session import session

# Responses are deliberately tiny transport sentinels, never real answer bags.
_MOCK = r'''
import json, os, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer

mode = os.environ['TL_MOCK']
assert 'TL_POLLUTED' not in os.environ
assert os.environ['RAYON_NUM_THREADS'] == '1'
assert os.environ['TRIPLELIGHT_HOST'] == '127.0.0.1'
count = 17 if mode == 'wrong' else 196608
n = 0

def reply():
    global n
    n += 1
    if mode == 'stall':
        time.sleep(10)
    return json.dumps({'mock': True, 'slot': n-1, 'pid': os.getpid()}).encode()+b'\n'

if sys.argv[1] != 'serve':
    assert len(sys.argv) == 7 and sys.argv[5] == '100000'
    print('ready', count, flush=True)
    for q in sys.stdin.buffer:
        assert q.startswith(b'SELECT ?s ?o ') and q.endswith(b'\n')
        raw = reply()
        if mode == 'bad_header':
            print('ok NaN 40960 1', flush=True)
            continue
        if mode == 'engine_timeout':
            print('timeout 111 0 0', flush=True)
            continue
        rows = 40961 if mode == 'bad_rows' else 40960
        print('ok 123', rows, len(raw), flush=True)
        if mode == 'short' and n == 2:
            sys.stdout.buffer.write(raw[:5])
            sys.stdout.buffer.flush()
            break
        sys.stdout.buffer.write(raw)
        sys.stdout.buffer.flush()
    sys.exit(3 if mode == 'exit3' else 0)

assert '--disk' in sys.argv and '--no-stats' in sys.argv
port = int(sys.argv[3])
class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def do_POST(self):
        assert self.path == '/sparql'
        assert self.headers['Connection'] == 'close'
        assert self.headers['Content-Type'] == 'application/sparql-query'
        assert self.headers['Accept'] == 'application/sparql-results+json'
        q = self.rfile.read(int(self.headers['Content-Length']))
        self.close_connection = True
        ready = q.startswith(b'SELECT (COUNT(*)')
        if ready:
            cell = {'type':'literal', 'datatype':'http://www.w3.org/2001/XMLSchema#integer',
                    'value':str(count)}
            raw = json.dumps({'head':{'vars':['n']},'results':{'bindings':[{'n':cell}]}}).encode()
        else:
            assert q.startswith(b'SELECT ?s ?o ') and b'\n' not in q
            raw = reply()
        timeout = not ready and mode == 'engine_timeout'
        if timeout:
            raw = b'query timed out'
        self.send_response(503 if timeout else 200)
        mime = 'text/plain' if not ready and mode == 'mime' else 'application/sparql-results+json'
        self.send_header('Content-Type', mime)
        self.send_header('Connection', 'close')
        if not ready and (mode in ('broken', 'ambiguous') or (n == 2 and mode == 'ok')):
            self.send_header('Transfer-Encoding', 'chunked')
            if mode == 'ambiguous':
                self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            for b in (raw[:8], raw[8:]):
                self.wfile.write(b'%x\r\n'%len(b)+b+b'\r\n')
            self.wfile.write(b'0\r\n' if mode == 'broken' else b'0\r\n\r\n')
        else:
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            if not ready and mode == 'short' and n == 2:
                raw = raw[:5]
            if not ready and mode == 'dribble':
                for octet in raw:
                    self.wfile.write(bytes([octet]))
                    time.sleep(.03)
            else:
                self.wfile.write(raw)

with HTTPServer(('127.0.0.1',port), Handler) as server:
    print('optimizer statistics: off', file=sys.stderr, flush=True)
    print(f'serving SPARQL at http://127.0.0.1:{port}/sparql', file=sys.stderr, flush=True)
    server.serve_forever()
'''

_Q = b'SELECT ?s ?o WHERE { ?s <urn:mock> ?o }\n'
_REQUESTS = [(3, _Q), (1, _Q), (3, _Q)]


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.child = self.root / 'mock'
        self.child.write_text('#!' + sys.executable + ' -I\n' + _MOCK, encoding='ascii')
        self.child.chmod(0o700)
        self.base = self.root / 'empty'
        self.base.mkdir()

    def launch(self, api, scenario, **opts):
        self.out = self.root / f'{api}-{scenario}'
        with patch.dict(os.environ, {'TL_POLLUTED': 'bad'}):
            result = session(mode=api, binary=self.child, base=self.base, requests=_REQUESTS,
                             out=self.out, controls={'TL_MOCK':scenario}, startup_s=5, **opts)
        self.assertEqual(json.loads((self.out/'session.json').read_bytes()), result)
        self.assertEqual(len(result['calls']), len(_REQUESTS))
        self.assertGreater(result['peak_bytes'], 0)
        self.assertGreaterEqual(result['cpu_us'], 0)
        return result

    def test_success(self):
        for api in ('ids', 'http'):
            result = self.launch(api, 'ok')
            self.assertTrue(result['transport_ok'])
            self.assertEqual(result['clock'], api + '_ns')
            with self.assertRaises(ChildProcessError):
                os.waitpid(result['pid'], os.WNOHANG)
            self.assertEqual(result['exit_code'], 0 if api == 'ids' else -15)
            for i, r in enumerate(result['calls']):
                self.assertEqual(r['case'], _REQUESTS[i][0])
                self.assertEqual(r['query_sha256'], hashlib.sha256(_Q[:-1]).hexdigest())
                self.assertEqual(r['input_sha256'], hashlib.sha256(_Q).hexdigest())
                raw = (self.out/r['file']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), r['sha256'])
                self.assertEqual(json.loads(raw), {'pid':result['pid'], 'slot':i, 'mock':True})
                if api == 'ids':
                    self.assertEqual(r['ids_ns'], 123)
                    self.assertNotIn('http_ns', r)
                else:
                    self.assertGreater(r['http_ns'], 0)
                    self.assertNotIn('ids_ns', r)
                    self.assertEqual(r['framing'], 'chunked' if i == 1 else 'length')

    def test_wrong_graph(self):
        for api in ('ids', 'http'):
            report = self.launch(api, 'wrong')
            self.assertEqual(report['status'], 'wrong_snapshot')
            self.assertTrue(all(r['status'] == 'unissued' for r in report['calls']))

    def test_incomplete_on_second_exchange(self):
        for api in ('ids', 'http'):
            report = self.launch(api, 'short')
            self.assertFalse(report['transport_ok'])
            self.assertEqual([r['status'] for r in report['calls']], ['ok','truncated','unissued'])
            self.assertEqual((self.out/'001.partial').read_bytes(), b'{"moc')

    def test_rejected_wire(self):
        for api, case, why in (
                ('ids','bad_header','bad_header'), ('ids','bad_rows','wrong_id_rows'),
                ('ids','exit3','bad_shutdown'), ('http','mime','invalid_answer'),
                ('http','ambiguous','bad_frame'), ('http','broken','truncated')):
            with self.subTest(api=api, case=case):
                report = self.launch(api, case)
                self.assertFalse(report['transport_ok'])
                self.assertEqual(report['status'], why)

    def test_limits(self):
        for api in ('ids', 'http'):
            self.assertEqual(self.launch(api, 'stall', timeout_s=.15, grace_s=.05)['status'],
                             'client_timeout')
            self.assertEqual(self.launch(api, 'engine_timeout')['status'], 'timeout')
            self.assertEqual(self.launch(api, 'cap', max_bytes=3)['status'], 'oversized_bytes')

    def test_total_deadline(self):
        r = self.launch('http', 'dribble', timeout_s=.15, grace_s=.05)
        self.assertEqual(r['status'], 'client_timeout')
        self.assertTrue(all(c['status'] == 'unissued' for c in r['calls'][1:]))

    def test_reject_multiline(self):
        with self.assertRaises(ValueError):
            session(mode='ids', binary=self.child, base=self.base, requests=[('X',_Q+_Q)],
                    out=self.root/'should-not-exist')


if __name__ == '__main__':
    unittest.main()
