"""One sequential worker for a caller-supplied PSO schedule. Python 3.12, Darwin/Linux."""
from contextlib import contextmanager
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import threading
import time

__all__ = ['session']
_COUNT = b'SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }'
_MIME = 'application/sparql-results+json'
_STATUS = {'ok', 'timeout', 'memory_limit', 'unsupported', 'syntax', 'storage_error',
           'unexpected_result', 'error', 'oversized_rows', 'oversized_bytes'}
_NOW = time.perf_counter_ns


class _Fail(Exception):
    pass


def _require(test, reason='bad_frame'):
    if not test:
        raise _Fail(reason)


def _save(path, data):
    with path.open('xb') as f:
        f.write(data)


def _json(record):
    return (json.dumps(record, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()


def _unique(items):
    obj = dict(items)
    _require(len(obj) == len(items), 'duplicate_key')
    return obj


@contextmanager
def _limit(seconds):
    def expire(*_):
        raise _Fail('client_timeout')
    previous = signal.signal(signal.SIGALRM, expire)
    try:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def _copy(stream, n, body, cap):
    _require(n <= cap - len(body), 'oversized_bytes')
    while n:
        part = stream.read1(min(n, 256 << 10))
        _require(part, 'truncated')
        body.extend(part)
        n -= len(part)


def _http_body(response, body, cap):
    # Match the explicit length and chunk framing in wdbench/framed.py.
    headers = response.headers
    lengths = headers.get_all('Content-Length', [])
    transfer = headers.get_all('Transfer-Encoding', [])
    fp = response.fp
    _require(not headers.defects and not headers.get_all('Content-Encoding'))
    if not transfer:
        _require(len(lengths) == 1 and re.fullmatch('[0-9]{1,19}', lengths[0]))
        _copy(fp, int(lengths[0]), body, cap)
        return
    _require(not lengths and len(transfer) == 1 and transfer[0].lower() == 'chunked')
    while True:
        line = fp.readline(20)
        _require(re.fullmatch(rb'[a-fA-F0-9]{1,16}\r\n', line))
        size = int(line, 16)
        _copy(fp, size, body, cap)
        _require(fp.read(2) == b'\r\n', 'truncated')
        if not size:
            return


def _post(port, q, record, body, cap, timeout):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)
    headers = {'Accept': _MIME, 'Content-Type': 'application/sparql-query', 'Connection': 'close'}
    try:
        t = _NOW()
        conn.request('POST', '/sparql', q, headers)
        with conn.getresponse() as r:
            record['http_status'] = r.status
            _http_body(r, body, cap)
            elapsed = _NOW() - t
            record['framing'] = 'chunked' if r.chunked else 'length'
            if r.status != 200:
                if r.status == 503 and body == b'query timed out':
                    raise _Fail('timeout')
                if r.status == 503 and body.startswith(b'query needs more memory than its budget'):
                    raise _Fail('memory_limit')
                raise _Fail('http_error')
            _require(body and len(r.headers.get_all('Content-Type', [])) == 1 and
                     r.headers.get_content_type() == _MIME, 'invalid_answer')
            record['http_ns'] = elapsed
    finally:
        conn.close()


def _ids(proc, q, record, body, cap):
    proc.stdin.write(q + b'\n')
    proc.stdin.flush()
    line = proc.stdout.readline(128)
    record['_header'] = line
    match = re.fullmatch(rb'([a-z_]+) ([0-9]{1,20}) ([0-9]{1,20}) ([0-9]{1,20})\n', line)
    _require(match, 'bad_header')
    status = match[1].decode('ascii')
    ns, rows, size = map(int, match.groups()[1:])
    _require(status in _STATUS and (status == 'ok') == bool(size), 'bad_header')
    record.update(id_rows=rows, declared_bytes=size)
    if status != 'ok':
        record['failure_ns'] = ns
        raise _Fail(status)
    _copy(proc.stdout, size, body, cap)
    _require(rows == 40960, 'wrong_id_rows')
    _require(ns > 0, 'invalid_clock')
    record['ids_ns'] = ns


def _gone(proc, report, block=False):
    # Popen.poll()/wait() would consume the only per-child peak RSS record.
    if proc.returncode is not None:
        return True
    pid, status, ru = os.wait4(proc.pid, 0 if block else os.WNOHANG)
    if not pid:
        return False
    proc.returncode = os.waitstatus_to_exitcode(status)
    report.update(exit_code=proc.returncode,
                  peak_bytes=ru.ru_maxrss * (1 if sys.platform == 'darwin' else 1024),
                  user_us=round(ru.ru_utime * 1e6), system_us=round(ru.ru_stime * 1e6),
                  cpu_us=round((ru.ru_utime + ru.ru_stime) * 1e6),
                  minflt=ru.ru_minflt, majflt=ru.ru_majflt, inblock=ru.ru_inblock,
                  oublock=ru.ru_oublock, nvcsw=ru.ru_nvcsw, nivcsw=ru.ru_nivcsw)
    return True


def _stop(proc, report, mode, normal):
    early = _gone(proc, report)
    action = 'already_exited' if early else 'eof'
    if normal and proc.stdin:
        try:
            proc.stdin.close()
        except BrokenPipeError:
            early = True

    def wait_short():
        end = time.monotonic() + 2
        while not _gone(proc, report) and time.monotonic() < end:
            time.sleep(.005)

    if mode == 'ids' and normal:
        wait_short()
    for sig in (signal.SIGTERM, signal.SIGKILL):
        if _gone(proc, report):
            break
        action = sig.name
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            pass
        if sig == signal.SIGTERM:
            wait_short()
        else:
            _gone(proc, report, block=True)
    report['stop'] = action
    if proc.stdin and not proc.stdin.closed:
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
    if proc.stdout:
        if normal and proc.stdout.read(1):
            early = True
        proc.stdout.close()
    expected = ('eof', 0) if mode == 'ids' else ('SIGTERM', -signal.SIGTERM)
    return not early and (action, proc.returncode) == expected


def _ready(proc, report, port, root, timeout):
    if port is None:
        line = proc.stdout.readline(128)
        _save(root / 'ready.header', line)
        _require(line == b'ready 227328\n', 'wrong_snapshot')
    else:
        # Wait for this child's bind confirmation before connecting.
        bound = f'serving SPARQL at http://127.0.0.1:{port}/sparql'.encode()
        with (root / 'worker.stderr').open('rb') as log:
            while True:
                _require(not _gone(proc, report), 'startup_exit')
                log.seek(0)
                lines = log.read(65536).splitlines()
                if bound in lines:
                    _require(b'optimizer statistics: off' in lines, 'stats_not_off')
                    break
                time.sleep(.01)
        body = bytearray()
        try:
            _post(port, _COUNT, {}, body, 4096, timeout)
        finally:
            _save(root / 'ready.srj', body)
        expected = {'type': 'literal', 'value': '227328',
                    'datatype': 'http://www.w3.org/2001/XMLSchema#integer'}
        _require(json.loads(body, object_pairs_hook=_unique) ==
                 {'head': {'vars': ['n']}, 'results': {'bindings': [{'n': expected}]}},
                 'wrong_snapshot')
    _require(not _gone(proc, report), 'startup_exit')


def _ask(proc, port, q, rec, root, cap, limit):
    body = bytearray()
    rec['status'] = 'interrupted'
    before = _NOW()
    try:
        with _limit(limit):
            if port is None:
                _ids(proc, q, rec, body, cap)
            else:
                _post(port, q, rec, body, cap, limit)
        rec['status'] = 'ok'
    except _Fail as exc:
        rec['status'] = str(exc)
    except TimeoutError:
        rec['status'] = 'client_timeout'
    except (OSError, ValueError, EOFError, http.client.HTTPException):
        rec['status'] = 'transport_error'
    finally:
        rec['wall_ns'] = _NOW() - before
        if '_header' in rec:
            _save(root / f"{rec['slot']:03d}.header", rec.pop('_header'))
        suffix = 'srj' if rec['status'] == 'ok' else 'partial'
        path = root / f"{rec['slot']:03d}.{suffix}"
        _save(path, body)
        rec.update(file=path.name, bytes=len(body), sha256=hashlib.sha256(body).hexdigest())


def session(*, mode, binary, base, requests, out, controls=None,
            timeout_s=60, grace_s=2, startup_s=30, cache_mib=256,
            memory_mib=1024, max_bytes=32 << 20, rayon_threads=1):
    """Run ordered (case_id, query_bytes) pairs in one child. No retries or grading."""
    if (mode not in ('ids', 'http') or sys.platform not in ('darwin', 'linux')
            or threading.current_thread() is not threading.main_thread()
            or any(signal.getitimer(signal.ITIMER_REAL))
            or signal.getsignal(signal.SIGCHLD) == signal.SIG_IGN):
        raise ValueError('need a POSIX main thread with free timer and child reaping')
    if (not all(type(v) is int and v > 0 for v in (cache_mib, memory_mib, max_bytes, rayon_threads))
            or not all(type(v) in (float, int) and 0 <= v <= 86400 and math.isfinite(v)
                       for v in (timeout_s, startup_s, grace_s)) or min(timeout_s, startup_s) == 0):
        raise ValueError('invalid limits')
    controls = dict(controls or {})
    if not all(re.fullmatch(r'TL_[A-Z_0-9]+|TRIPLELIGHT_TRACE_PLAN', k) and
               re.fullmatch(r'[-a-zA-Z0-9=_,.:]+', v) for k, v in controls.items()):
        raise ValueError('expected explicit scalar engine switches')
    calls, lines = [], []
    for i, (case, raw) in enumerate(requests):
        raw = raw.encode() if isinstance(raw, str) else raw
        if type(case) not in (str, int) or type(raw) is not bytes:
            raise ValueError('expected case ID and query bytes')
        q = raw[:-2] if raw.endswith(b'\r\n') else raw.removesuffix(b'\n')
        if (len(q) > 4096 or re.search(rb'[\x00\r\n]', q) or
                not re.match(rb'\s*SELECT\s+\?s\s+\?o\b', q, re.I)):
            raise ValueError('expected one SELECT ?s ?o line')
        q.decode('utf-8', errors='strict')
        lines.append(q)
        calls.append(dict(slot=i, case=case, status='unissued',
                          query_sha256=hashlib.sha256(q).hexdigest(),
                          input_sha256=hashlib.sha256(raw).hexdigest()))
    if not calls:
        raise ValueError('empty session')
    binary = Path(binary).resolve(strict=True)
    base = Path(base).resolve(strict=True)
    root = Path(out).absolute()
    if root.resolve().is_relative_to(base):
        raise ValueError('outputs must be separate from the disk snapshot')
    root.mkdir(mode=0o700)
    scratch = root / 'scratch'
    scratch.mkdir(mode=0o700)
    env = dict(controls, PATH=os.defpath, LC_ALL='C', TZ='UTC', RAYON_NUM_THREADS=str(rayon_threads),
               TRIPLELIGHT_HOST='127.0.0.1', TRIPLELIGHT_SCRATCH_DIR=str(scratch), TMPDIR=str(scratch))
    report = dict(schema='pso-worker-1', mode=mode, calls=calls, triples=227328, rows=40960,
                  clock=mode+'_ns', id_row_cap=100000, cache_mib=cache_mib,
                  memory_mib=memory_mib, max_bytes=max_bytes,
                  timeout_s=timeout_s, grace_s=grace_s, startup_s=startup_s,
                  rayon_threads=rayon_threads, controls=controls, status='startup',
                  transport_ok=False, platform=sys.platform)
    _save(root / 'start.json', _json(report))
    proc = port = None
    start = _NOW()
    try:
        if mode == 'ids':
            cmd = [binary, base, str(cache_mib), str(timeout_s), str(memory_mib), '100000', str(max_bytes)]
            stream = subprocess.PIPE
        else:
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0))
                port = s.getsockname()[1]
            cmd = [binary, 'serve', base, str(port), '--disk', '--no-stats',
                   f'--cache-mb={cache_mib}', f'--query-memory-mb={memory_mib}',
                   f'--query-timeout={timeout_s}']
            stream = subprocess.DEVNULL
        with (root / 'worker.stderr').open('xb') as log:
            proc = subprocess.Popen(cmd, env=env, cwd=root, stdin=stream, stdout=stream,
                                    stderr=log, start_new_session=True)
        report['pid'] = proc.pid
        with _limit(startup_s):
            _ready(proc, report, port, root, startup_s)
        report.update(startup_ns=_NOW()-start, status='running')
        for q, row in zip(lines, calls, strict=True):
            _require(not _gone(proc, report), 'exited_between_requests')
            _ask(proc, port, q, row, root, max_bytes, timeout_s + grace_s)
            if row['status'] != 'ok':
                raise _Fail(row['status'])
        report['status'] = 'ok'
    except _Fail as exc:
        report['status'] = str(exc)
    except (OSError, ValueError, EOFError, http.client.HTTPException) as exc:
        report.update(status='worker_failure', error_class=type(exc).__name__)
    except BaseException:
        report['status'] = 'interrupted'
        raise
    finally:
        if proc is not None:
            clean = _stop(proc, report, mode, report['status'] == 'ok')
            if report['status'] == 'ok' and not clean:
                report['status'] = 'bad_shutdown'
        report.update(session_ns=_NOW()-start, transport_ok=report['status'] == 'ok')
        _save(root / 'session.json', _json(report))
    return report
