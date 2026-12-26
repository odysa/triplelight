import io
import json
import unittest
from hashlib import sha256
from .emit import rust
from .evidence import _archive, _stable_counters
from .independently import brute
from .projection import Invalid, compile_plan, cuts
from .replay import expected
from .verify import validate,FILES
from .workloads import Request,graphs,requests


def example(name,rate="quarter",meet=True,reverse=False,inverse=False):
    graph=next(g for g in graphs() if g.name==name)
    return Request(graph,rate,meet,reverse,inverse)


def records(job):
    """Parser loopback only. These records carry no native provenance."""
    a=expected(job)
    a.meter.update(scheduler_ns=0,probe_ns=0,peak_bytes=0,watermark_bytes=0,union_bytes=0)
    return [a.trace,a.meter,a.answer]


def streams(lines):
    return {k:io.BytesIO(b"".join(line[i] for line in lines))
            for i,k in enumerate(FILES)}


def encode(items):
    return [json.dumps(item).encode()+b"\n" for item in items]


class Tests(unittest.TestCase):
    def test_driver_and_registry(self):
        self.assertEqual(sha256(rust().encode()).hexdigest(),
                         "f2909ff1146264d140bc96be43cf2c37c76b967bd7f729e3b44d7760534331a6")
        jobs=list(requests())
        self.assertEqual((len(jobs),len({j.key for j in jobs})),(432,432))
        simulated=[encode(records(j)) for j in jobs]
        result=validate(streams(simulated),jobs)
        self.assertEqual(result["verified_records"],432)
        self.assertEqual(result["status"],"consistent")
        self.assertEqual(result["counts"]["composite_early"],328)
        self.assertEqual(result["counts"]["composite_waived"],76)

    def test_one_denominator(self):
        job=example("floor","equal",False)
        a=expected(job)
        self.assertEqual(a.cost,(15,17,32))
        self.assertEqual(a.optima,(7,8,16))
        self.assertNotIn((7,8,15),list(cuts(compile_plan(job))))

    def test_meeting_can_raise_price(self):
        direct = expected(example("fee_boundary", "double", False))
        meeting = expected(example("fee_boundary", "double", True))
        self.assertEqual(direct.cost, (19, 23, 65))
        self.assertEqual(meeting.cost, (20, 23, 66))
        self.assertEqual((direct.optima.weighted, meeting.optima.weighted), (38, 38))
        self.assertEqual(direct.meter["composite_waived"], 1)
        self.assertEqual(meeting.meter["composite_waived"], 0)
        self.assertEqual(direct.answer["rows"], meeting.answer["rows"])

    def test_every_cut(self):
        for job in requests():
            self.assertEqual(list(cuts(compile_plan(job))),list(brute(job)))

    def test_direct_round_and_physical_direction(self):
        for rev in (False,True):
            for inv in (False,True):
                r=expected(example("floor","double",False,rev,inv))
                self.assertEqual((r.cost.weighted,r.optima.weighted),(47,24))
                self.assertEqual(r.meter["rounds"],9)
                self.assertEqual(r.trace["events"][-1][3:],
                    ["f" if rev else "r",999,8,11,False])
                self.assertEqual(r.trace["events"][0][3],"r" if rev else "f")
                self.assertEqual(r.trace["decisions"][-1][3],"forward" if rev else "reverse")

    def test_strict_head_waiver_and_continuation(self):
        for name,f,u,r,rank in (("start",18,14,14,12),("interior",14,12,12,9)):
            a=expected(example(name))
            self.assertEqual([a.meter[f"composite_{x}"] for x in ("f","u","r")],[f,u,r])
            self.assertEqual([e for e in a.trace["events"] if e[0]==rank],
                             [[rank,11,999,"r",999,rank-2 if name=="start" else rank-1,60,False]])
            self.assertEqual(a.meter["composite_waived"],1)
            self.assertEqual(a.meter["posting_commits"],a.meter["posting_visits"])

    def test_owner_first_and_skips(self):
        a=expected(example("owners"))
        self.assertEqual(a.trace["skips"][-2:],
                         [[14,23,999,20,20,1],[14,23,999,22,22,1]])
        self.assertEqual(a.answer["rows"],[[23,999,5],[24,999,6],[25,999,8],[25,999,10]])
        self.assertEqual(a.meter["positive_after_skip"],1)

    def test_exhaustion_priority(self):
        a=expected(example("drain",meet=False))
        self.assertEqual(a.trace["decisions"][-2:],
                         [[10,11,999,"exhaust",False],[10,21,999,"reverse",True]])
        self.assertEqual(a.meter["union_vertices"],0)
        self.assertTrue(a.trace["events"][-1][-1])

    def test_identities_and_predicate(self):
        a=expected(example("cycle"))
        self.assertEqual(a.trace["decisions"][0],[2,999,999,"meet",True])
        self.assertEqual(expected(example("absent")).answer["rows"],[])
        a=expected(example("other_domain"))
        self.assertEqual(a.answer["rows"],[[999,999,2]])
        self.assertEqual(a.meter["counts"],2)
        self.assertEqual(a.trace["decisions"][0],[0,999,999,"zero",True])
        a=expected(example("missing"))
        self.assertEqual(a.trace["events"],[])
        self.assertEqual(a.optima.weighted,0)
        a=expected(example("known_empty"))
        self.assertEqual(len(a.trace["events"]),2)

    def test_maximum_end(self):
        a=expected(example("maximum","equal"))
        self.assertEqual(a.meter["events"]-a.meter["seeks"],2)

    def test_mutations(self):
        changes=[
            lambda t,m,a: t.update(v=15),
            lambda t,m,a: t["events"].reverse(),
            lambda t,m,a: t["events"][0].__setitem__(7,0),
            lambda t,m,a: t["events"][0].__setitem__(0,True),
            lambda t,m,a: t["decisions"].pop(),
            lambda t,m,a: t["skips"][-1].__setitem__(4,20),
            lambda t,m,a: m.update(composite_extra=0),
            lambda t,m,a: m.update(composite_quotes=100),
            lambda t,m,a: m.update(composite_waived=False),
            lambda t,m,a: m.update(trace_omitted=True),
            lambda t,m,a: m.update(fallback=True),
            lambda t,m,a: m.update(reason="capacity"),
            lambda t,m,a: m.update(posting_extensions=100),
            lambda t,m,a: a["rows"].pop(),
            lambda t,m,a: a["rows"].reverse(),
            lambda t,m,a: a.update(ok=1),
            lambda t,m,a: a.update(case="secret-marker")
        ]
        job=example("owners")
        for i,change in enumerate(changes):
            with self.subTest(change=i):
                items=records(job)
                change(*items)
                result=validate(streams([encode(items)]),[job])
                self.assertEqual(result["status"],"rejected")
                self.assertNotIn("counts",result)
                self.assertNotIn("secret-marker",json.dumps(result))

    def test_incomplete_or_ambiguous_records(self):
        job=example("owners")
        row=encode(records(job))
        for bad in (b"",b"{}\n",b'{"x":1,"x":1}\n',b'{"x":NaN}\n',b'{"v":76.0}\n',
                    b'\xff\n',row[0].rstrip()):
            result=validate(streams([[bad,*row[1:]]]),[job])
            self.assertEqual(result["status"],"rejected")
        result=validate(streams([row,row]),[job])
        self.assertEqual(len(result["failures"]),3)


    def test_archive_rejection_precedes_inflate(self):
        from gzip import compress

        data = compress(b"sample", mtime=0)
        pin = dict(sha256=sha256(data).hexdigest(), bytes=len(data), uncompressed_bytes=6)
        self.assertEqual(_archive(data, pin), b"sample")
        for bad in (data[:-1], data[:-1] + b"X"):
            with self.assertRaises(Invalid):
                _archive(bad, pin)
        with self.assertRaises(Invalid):
            _archive(data, {**pin, "uncompressed_bytes": 5})

    def test_profile_differences(self):
        base = b'{"peak_bytes":1,"probe_ns":7}'
        self.assertEqual(_stable_counters(base, base.replace(b"7", b"6")), {"probe_ns": 1})
        for changed in (base.replace(b"1", b"2"), base.replace(b"1", b"true"), b"{}"):
            with self.assertRaises(Invalid):
                _stable_counters(base, changed)

if __name__=="__main__":
    unittest.main()
