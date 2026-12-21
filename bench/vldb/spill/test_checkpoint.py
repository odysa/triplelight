"""Position, byte-price and tamper checks on checkpoint diagnostics."""
import unittest

from .checkpoint_report import (
    ROOT, SOURCES, bound, extract, jobs, plan, results, verify,
)


class CheckpointSpill(unittest.TestCase):
    def test_entire_matrix(self):
        report=results()
        self.assertEqual(report["checks"],{
            "clip":3,"credit":3,"codec":6,"quota":2,"interrupt":2,"public":18
        })
        self.assertEqual(len(report["failed"]),25)
        self.assertEqual(len(report["injected"]),8)
        for mode, answer in zip(plan.MODES,(
            (0,0,591744,604516,0),
            (0,64340,527404,540176,0),
            (1523,73732,518012,530784,36552),
        ),strict=True):
            row=report["cohorts"]["all"][mode]
            self.assertEqual((row["completed"],row["rewinds"],row["headers"]),(96,70,2184528))
            self.assertEqual(tuple(row[k] for k in (
                "kept","skipped_bytes","replay_consumed","replay_fetched","extra_admitted"
            )),answer)

    def test_variable_width_and_exact_boundary(self):
        q=jobs((ROOT/"checkpoint.tsv").read_text())
        partial=q["compressed",256,296,219,"back"]["hold"]
        self.assertEqual(partial["kept"],1)
        self.assertEqual(partial["within_probe"],1)
        self.assertEqual(partial["skipped_records"],183)
        self.assertEqual(partial["skipped_bytes"],92*24+91*28)
        self.assertEqual(partial["replay_consumed"],3616+73*8)
        final=q["single",440,270,259,"back"]["hold"]
        self.assertEqual(final["discarded"],0)
        self.assertEqual(final["kept"],258)
        self.assertEqual(final["replay_records"],441)
        self.assertEqual(final["replay_consumed"],440*32+8)
        first=q["terminal",256,513,36,"back"]
        self.assertEqual(first["restart"]["replay_consumed"],10240)
        self.assertEqual(first["hold"]["replay_consumed"],8200)
        self.assertEqual(first["hold"]["peak"]-first["restart"]["peak"],24)

    def test_only_one_cheapest_path(self):
        proof=bound.uniqueness()
        self.assertEqual(proof,dict(matrices=350,starts=87532,reachable=59800,
                                    two=6807,multiple_shortest=17918))
        result=bound.sharp()
        self.assertEqual(result["path"],(397,829))
        self.assertEqual(result["keep"],216)
        self.assertEqual(result["extra"],864)
        self.assertEqual(result["peaks"][-1][-1],64056)
        # Keeping rows cannot change the credited set of future pairs.
        wrong=plan.prior.base.schedule("double_credit",64,64,27,62713)
        self.assertEqual(wrong,(126,))
        self.assertEqual(plan.prior.base.schedule("double_credit",40,64,27,62713),(70,))

    def test_all_receipts_fail_closed(self):
        for source,(marker,fields,_) in SOURCES.items():
            suffix="" if source=="joins" else "-"+source
            original=(ROOT/f"checkpoint{suffix}.tsv").read_text()
            lines=original.splitlines()
            log="\n".join("test ... "+marker+row for row in lines[1:])
            self.assertEqual(extract(log,source)+"\n",original)
            for bad in (log+" more",log+"\n"+log,""):
                with self.assertRaises(ValueError):
                    extract(bad,source)
            for bad in (original+lines[-1],"\n".join(lines[:-1]),original.rstrip()+"1"):
                with self.assertRaises(ValueError):
                    verify(bad,source)
            for i in range(len(fields)):
                corrupt=lines[1].split("\t")
                corrupt[i]+="1"
                with self.assertRaises(ValueError):
                    verify("\n".join([lines[0],"\t".join(corrupt),*lines[2:]]),source)
