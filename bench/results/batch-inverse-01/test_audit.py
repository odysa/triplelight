"""Archive boundary attacks and signed, process-local checks for both experiments."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
import gzip
import math
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit import Contrast, Direction, KEYS, Receipt, audit
from evidence import ARMS, COLUMNS, HERE, PINS, Panel, read_release, sha_rows
from report import records, render
from replay import canonical, replay


class TestArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw, cls.tables = read_release("A116", HERE/"A116")

    def test_regenerate_all_nine_tables(self):
        z, primary = replay(HERE/"A116", PINS["A116"])
        self.assertEqual(z, [455,45,0])
        self.assertEqual([int(r["losses"]) for r in primary], [0,10,18,4,8,6])
        self.assertEqual([int(r["ties"]) for r in primary], [1,0,0,0,0,0])

    def test_cross_release_and_resealed_mutation(self):
        with self.assertRaisesRegex(ValueError, "untrusted index"):
            read_release("A115", HERE/"A116")
        with TemporaryDirectory() as name:
            path = Path(name)/"A116"
            shutil.copytree(HERE/"A116", path)
            old = path/"panel.json.gz"
            panel = deepcopy(self.raw)
            panel[0]["turns"][1][7] += 1
            panel[0]["stdout"] = sha_rows([COLUMNS,*panel[0]["turns"]])
            old.write_bytes(gzip.compress(canonical(panel), mtime=0))
            with self.assertRaisesRegex(ValueError, "untrusted panel"):
                read_release("A116",path)
            # Even an attacker who recalculates all internal hashes cannot set the release pin.
            index = path/"index.json"
            meta = json.loads(index.read_bytes())
            meta["files"][old.name] = hashlib.sha256(old.read_bytes()).hexdigest()
            index.write_bytes(canonical(meta))
            with self.assertRaisesRegex(ValueError, "untrusted index"):
                read_release("A116",path)

    def test_schedule_even_with_recomputed_stdout(self):
        for j,reason in [(0,"clock order"), (1,"clock order"), (2,"clock order"),
                         (3,"arm identity"), (4,"interval order"), (7,"zero block"), (8,"answer")]:
            with self.subTest(field=j):
                d = deepcopy(self.raw[0])
                line = d["turns"][0]
                line[j] = "band" if j == 3 else 0 if j == 7 else line[j]+1
                d["stdout"] = sha_rows([COLUMNS,*d["turns"]])
                with self.assertRaisesRegex(ValueError, reason):
                    Panel("A116",0,d)
        d = deepcopy(self.raw[0])
        d["turns"].pop()
        with self.assertRaisesRegex(ValueError, "turn count"):
            Panel("A116",0,d)

    def test_controls_and_wire(self):
        d = deepcopy(self.raw[0])
        q = d["routes"].index("drive_matrix")
        d["routes"][q:q+2] = ["drive_tiny"]*2
        with self.assertRaisesRegex(ValueError, "eligible census|smaller side changed|control route"):
            Panel("A116",0,d)
        d = deepcopy(self.raw[0])
        d["bytes"][5][1] += 1
        d["diagnostics"] = sha_rows([["verified",a,*s,24] for a,s in zip(ARMS["A116"], d["bytes"])])
        with self.assertRaisesRegex(ValueError, "wire or retained"):
            Panel("A116",0,d)
        d = deepcopy(self.raw[3])
        d["requests"][1][2] += 1
        with self.assertRaisesRegex(ValueError, "reversed operands"):
            Panel("A116",3,d)
        d = deepcopy(self.raw[3])
        d["requests"][1].extend([1,3])
        with self.assertRaisesRegex(ValueError, "request type"):
            Panel("A116",3,d)

    def test_duplicate_and_missing_reports(self):
        original = self.tables["omit"][0]
        with self.assertRaisesRegex(ValueError, "duplicate row"):
            Receipt([original]*2, KEYS["omit"])
        with self.assertRaisesRegex(ValueError, "missing row"):
            Receipt([],KEYS["omit"]).consume(**original)

    def test_altered_delta_even_if_panel_total_is_preserved(self):
        rows = deepcopy(self.tables["directions"])
        k = ["panel", "arm", "reference", "family"]
        self.assertEqual([rows[0][t] for t in k[:3]], [rows[1][t] for t in k[:3]])
        for i,delta in enumerate([10,-10]):
            rows[i]["delta_f"] = str(int(rows[i]["delta_f"])+delta)
        with self.assertRaisesRegex(ValueError, "delta_f mismatch"):
            Receipt(rows, KEYS["directions"]).consume(**self.tables["directions"][0])

    def test_counterexample_to_total_time_inference(self):
        # A tie in paired medians can coexist with a large signed loss.
        d = Direction([(1,0,1)]*6+[(1,1,3)]*5+[(1,1,301)], [(1,1,2)]*12)
        self.assertEqual((d.label,d.ratios[2],d.delta), ("tie",Fraction(1),298))
        self.assertIsNone(d.ratios[1])
        self.assertEqual(d.zeros[1], (6,0))
        reverse = Direction([(0,1,1)]+[(1,1,1)]*11, [(1,1,1)]*12)
        self.assertIsNone(reverse.ratios[0])
        self.assertEqual(reverse.ratios[1], 1)
        with self.assertRaisesRegex(ValueError, "matched rounds"):
            Direction([(1,1,1)]*11, [(1,1,1)]*12)


class TestReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panels = [audit(v) for v in ("A115","A116")]

    def test_view_counts(self):
        actual = {}
        for name in ("overview","clocks","strata","directions","omissions","turns","zeros","sizes"):
            actual[name] = sum(1 for _ in records(self.panels,name))
        self.assertEqual(actual, dict(overview=54,clocks=5184,strata=1980,directions=4320,
                                      omissions=2385,turns=20736,zeros=899,sizes=72))
        with self.assertRaisesRegex(ValueError,"release assignment"):
            render(self.panels[::-1], "overview", io.StringIO())

    def test_published_overview(self):
        fresh = io.StringIO()
        render(self.panels, "overview", fresh)
        actual = fresh.getvalue().splitlines()
        printed = (HERE/"overview.tsv").read_text(encoding="ascii").splitlines()
        self.assertEqual(printed[0], actual[0])
        fields = printed[0].split("\t")
        self.assertEqual(len(printed), 55)
        for a,b in zip(actual[1:],printed[1:],strict=True):
            for field,x,y in zip(fields,a.split("\t"),b.split("\t"),strict=True):
                if field == "block_gmean":
                    self.assertTrue(math.isclose(float(x),float(y),rel_tol=1e-13))
                else:
                    self.assertEqual(x,y)

    def test_timer_census(self):
        clock = Counter((r["experiment"],r["interval"]) for r in records(self.panels,"zeros"))
        self.assertEqual(dict(clock), {("A115","single"):395, ("A115","pair"):4,
                                      ("A116","single"):455, ("A116","pair"):45})
        for release in self.panels:
            for panel in release:
                for arm in panel.arms:
                    direct_total = sum(r[7] for r in panel.turns if r[3]==arm)
                    self.assertEqual(direct_total, sum(r[2] for q in panel.cells[arm] for r in q))

    def test_omissions_require_both_orientations(self):
        p = self.panels[1][0]
        c = Contrast(p,"band-lift","band")
        with self.assertRaisesRegex(ValueError,"mirrored omissions"):
            c.drop(list(range(1,24)))
        with self.assertRaisesRegex(ValueError,"arm ordering"):
            Contrast(p, "band-lift","interval")
        with self.assertRaisesRegex(ValueError,"subset"):
            c.compare([0,1,0])
        dropped = c.drop(p.groups()["band_matrix"])
        self.assertEqual(len(dropped),3)
        self.assertTrue(all(r["matrix_directions"]==2 and r["requests"]==4 for r in dropped))

    def test_diagonal_equivalence_for_a115_layout_controls(self):
        for p in self.panels[0]:
            a,b,c,d = [Contrast(p, x, y) for x,y in (
                ("interval","direct"),("lift","direct-lift"),("direct-lift","direct"),("lift","interval"))]
            for q in range(24):
                self.assertEqual(a.directions[q].delta+d.directions[q].delta,
                                 c.directions[q].delta+b.directions[q].delta)

    def test_weighting_and_mirrored_exclusions(self):
        for release, offset, family, removed, kept in (
                (0,3,"s_hit0",-899689381,104230079),
                (1,5,"s_miss1",25027838,-8934385)):
            p = self.panels[release][offset]
            c = Contrast(p,p.arms[5],"cross")
            all_ids = p.groups()["all"]
            drop, = [d for d in c.drop(all_ids) if d["excluded"] == family]
            self.assertEqual(drop["requests"],22)
            self.assertEqual(drop["delta"],kept)
            self.assertEqual(c.compare(all_ids)["delta"],removed+kept)
            self.assertLess(kept*(removed+kept),0)

    def test_eligible_misses_outcome_depends_on_reference(self):
        for p in self.panels[1][3:]:
            for suffix in ("_f","_r"):
                i = p.families.index("s_miss1"+suffix)
                self.assertEqual(p.routes[i],"drive_matrix")
                self.assertLess(Contrast(p,"band-lift","band").directions[i].delta,0)
                self.assertGreater(Contrast(p,"band-lift","cross").directions[i].delta,0)

    def test_nontarget_controls_and_discordance(self):
        rows = list(records(self.panels,"overview"))
        target = [r for r in rows if r["group"]=="band_matrix"]
        self.assertEqual([r["wins"] for r in target],[6,6,6,4,4,4])
        other = [r for r in rows if r["group"]=="band_other"]
        self.assertEqual(sum(r["count"] for r in other),114)
        self.assertEqual(sum(r["flips"] for r in other),14)
        self.assertEqual(sum(r["delta_ns"]>0 for r in other),3)
        rev = [(r["experiment"],r["panel"]) for r in rows if r["primary"]
               and r["block_gmean"]<1<r["summed_ratio"]]
        self.assertEqual(rev, [("A115","watdiv-extended"), ("A116","lubm-frozen"),
                               ("A116","lubm-extended"), ("A116","watdiv-extended")])


if __name__ == "__main__":
    unittest.main()
