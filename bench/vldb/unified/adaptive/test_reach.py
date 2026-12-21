"""Exhaustive checks for the independent layer oracle."""
from itertools import product
from unittest import TestCase

from reach_oracle import bfs, optimum


class Certificates(TestCase):
    def test_strict_distance_is_independent_of_seed(self):
        chain = {0:[1],1:[2]}
        self.assertEqual(bfs(chain,0),([[0],[1],[2]],{1:1,2:2}))
        chain[2] = [0]
        self.assertEqual(bfs(chain,0),([[0],[1],[2]],{1:1,2:2,0:3}))
        chain[0] += [0]
        self.assertEqual(bfs(chain,0),([[0],[1],[2]],{0:1,1:1,2:2}))

    def test_minimum_over_all_depth_assignments(self):
        pairs = [(0,0,1),(0,1,2),(1,0,3),(1,1,4),(0,0,5)]
        for a,b,c,d in product(range(4),repeat=4):
            matrix = [[a,b],[c,d]]
            stop = [[3,3],[3,3]]
            best = min(sum(x) for x in product(range(4),repeat=4)
                       if all((x[i]+x[j+2]>=matrix[i][j] if matrix[i][j]
                               else max(x[i],x[j+2])==3)
                              for i,j,_ in pairs))
            self.assertEqual(optimum(stop,matrix,pairs)["optimum"],best)

    def test_one_cheap_exhaustion_covers_many_absences(self):
        negative = [[0,0,0],[0,0,0]]
        edges = [(i,j,1) for i in range(2) for j in range(3)]
        cost = optimum([[1,20],[2,3,4]],negative,edges)
        self.assertEqual(cost["optimum"],9)
        selective = optimum([[1,20],[2,3,4]],negative,edges[:4])
        self.assertEqual(selective["optimum"],3)

    def test_block_cover_is_the_cheapest_union_of_complete_prefixes(self):
        import block_model as model
        class Costs:
            @staticmethod
            def cost(m):
                return sum((2,7,4,5)[k] for k in model.bits(m))
        archive=Costs()
        layers=[[[1,3],[6,8]],[[9,12],[2,4]]]
        edges=[(0,0,1),(0,1,1),(1,0,1),(1,1,1)]
        for a,b,c,d in product(range(3),repeat=4):
            distance=[[a,b],[c,d]]
            def valid(u,v,i,j):
                step=distance[i][j]
                return u+v>=step if step else max(u,v)==2
            best=min(archive.cost(model.union(
                mask for side in range(2) for i in range(2)
                for mask in layers[side][i][:x[2*side+i]]
            )) for x in product(range(3),repeat=4)
                if all(valid(x[i],x[2+j],i,j) for i,j,_ in edges))
            computed=model.exact(archive,*model.constraints(layers,edges,distance))
            self.assertEqual(computed["optimum"],best)

    def test_frozen_distance_packets_and_matching_receipts(self):
        from pathlib import Path
        import reach_panel
        records=Path(__file__).parent/"evidence"/"reach-v25.jsonl"
        rows=list(reach_panel.replay(records))
        self.assertEqual(len(rows),30)
        for row in rows:
            self.assertLessEqual(row["layers"],2*row["optimum"])
            if row["case"] in ("ontology","citations"):
                self.assertEqual(row["mass"],{"ontology":97,"citations":1306}[row["case"]])

    def test_physical_competition_and_negative_layer_control(self):
        from pathlib import Path
        import reach_panel
        for mode in ("auto","online"):
            ledger = Path(__file__).parent/"evidence"/("blocks-"+mode+"-v26.jsonl")
            rows = list(reach_panel.replay(ledger))
            self.assertEqual(len(rows),36)
            for cache,pair,shared,packed in zip(*(rows[i::4] for i in range(4)),strict=True):
                self.assertEqual(shared["bytes"],packed["bytes"])
                for result in (pair,shared,packed):
                    self.assertLessEqual(result["bytes"]-28,2*result["optimum"])
                if cache["case"]=="unequal":
                    self.assertGreater(cache["bytes"]-28,4*cache["optimum"])
                if cache["case"]=="citations" and mode=="auto":
                    self.assertGreater(shared["layers"],2*132)
                    self.assertLess(shared["bytes"],cache["bytes"])

    def test_inclusion_minimal_can_still_buy_too_many_bytes(self):
        from types import SimpleNamespace
        from block_model import delay
        class Three:
            tree = [SimpleNamespace(length=x) for x in (9,5,5)]
            @staticmethod
            def cost(mask):
                return sum(x.length for i,x in enumerate(Three.tree) if mask>>i&1)
        front = [{0:1},{0:6}]
        # Either the 9-byte block or both 5-byte blocks suffice.
        self.assertEqual(delay(Three,7,7,front,[(0,0)],False),6)
        self.assertEqual(delay(Three,7,7,front,[(0,0)],True),1)

    def test_delayed_openings_and_parent_priority_failures(self):
        from pathlib import Path
        import reach_panel
        for layout in ("auto","online"):
            receipt = Path(__file__).parent/"evidence"/("delay-"+layout+"-v27.jsonl")
            rows = list(reach_panel.replay(receipt))
            self.assertEqual(len(rows),45)
            exact_count=0
            for immediate,prune,choose,forced,fold in zip(*(rows[i::5] for i in range(5)),strict=True):
                self.assertEqual(choose["bytes"],fold["bytes"])
                exact_count+=int(prune["bytes"]==prune["optimum"]+28)
                if prune["case"] in ("equal","unequal","varying"):
                    self.assertLess(prune["bytes"],immediate["bytes"])
                    self.assertEqual(prune["bytes"],prune["optimum"]+28)
                if layout=="online" and prune["case"]=="ontology":
                    self.assertGreater(forced["bytes"],prune["bytes"])
            self.assertEqual(exact_count,8 if layout=="auto" else 7)

    def test_combined_cut_handles_cross_role_blocks_and_depth_prices(self):
        import joint_model as joint
        from block_model import bits
        class Costs:
            @staticmethod
            def cost(mask):
                return sum((2,7,4,5,3)[i] for i in bits(mask))
        required = [[[1,6],[6,24]],[[9,16],[2,20]]]
        fees = [[[1,4],[3,2]],[[8,7],[2,3]]]
        branched=0
        for matrix in product(range(3),repeat=4):
            d=[matrix[:2],matrix[2:]]
            for edges in [[(0,0,1),(0,1,2),(1,1,1)],[(i,j,1) for i in range(2) for j in range(2)]]:
                trial=joint.Cut(Costs(),required,edges,d)
                actual=trial.optimum(fees)
                branched+=int(actual["visited"]>1)
                best=min(sum(trial.bill((x[:2],x[2:]),fees))
                         for x in product(range(3),repeat=4)
                         if all((x[i]+x[2+j]>=d[i][j] if d[i][j] else max(x[i],x[2+j])==2)
                                for i,j,_ in edges))
                self.assertEqual(actual["total"],best)
        self.assertGreater(branched,0)

    def test_joint_physical_and_private_frontiers(self):
        from pathlib import Path
        import reach_panel
        for mode in ("auto","online"):
            log=Path(__file__).parent/"evidence"/("joint-"+mode+"-v28.jsonl")
            rows=list(reach_panel.replay(log))
            self.assertEqual(len(rows),54)
            for cache,delay,flat,label,line,exact in zip(*(rows[i::6] for i in range(6)),strict=True):
                for tag,sample in [("layer",flat),("label",label),("line",line)]:
                    self.assertLessEqual(sample["prices"][tag],2*sample["optimal"][tag])
                for field in ("positions","layers","bytes","prices","optimal"):
                    self.assertEqual(line[field],exact[field])
                if cache["case"]=="citations":
                    self.assertLess(2*label["positions"],cache["positions"])
                    self.assertGreater(delay["prices"]["line"],2*delay["optimal"]["line"])
                if cache["case"]=="equal":
                    self.assertGreater(label["bytes"],delay["bytes"])

    def test_registry_counts_active_occurrences_without_decoding_ids(self):
        from pathlib import Path
        import reach_panel
        for mode in ("auto","online"):
            log=Path(__file__).parent/"evidence"/("routes-"+mode+"-v29.jsonl")
            rows=list(reach_panel.replay(log))
            self.assertEqual(len(rows),36)
            for native,slots,links,transfer in zip(*(rows[i::4] for i in range(4)),strict=True):
                for sample in (slots,links,transfer):
                    self.assertEqual(sample["bytes"],native["bytes"])
                    self.assertEqual(sample["positions"],native["positions"])
                    self.assertEqual(sample["decoded"],0)
                self.assertEqual(slots["ranks"],native["decoded"])
                self.assertEqual(links["ranks"],native["decoded"])
                self.assertEqual(links["probes"],slots["hits"])
                if native["case"]=="ontology":
                    self.assertGreater(links["slots"],100*links["hits"])

    def test_paid_axis_limits_count_holes_and_the_absolute_minimum(self):
        from route_model import axis_price, Decisions
        high=(1<<64)-1
        self.assertEqual(axis_price({0,1,2},[0,1,2,3]),(13,30))
        self.assertEqual(axis_price({0,high},[0,5,high]),(29,18+2*35))
        self.assertEqual(axis_price({5,6,8},[6,7]),(21,2*52))
        self.assertEqual(axis_price({5,6,8},[0,9]),(21,0))
        trial=Decisions(80)
        self.assertFalse(trial.visit(7,{0},{high},1,34,193))
        self.assertTrue(trial.visit(7,{0},{high},1,34,194))
        self.assertTrue(trial.visit(7,{0},{high},1,34,0))
        self.assertEqual(trial.work["considered"],2)
        self.assertEqual(trial.work["allowance"],160)

    def test_selective_registration_is_paid_by_local_index_reads(self):
        from pathlib import Path
        import reach_panel
        import route_model
        for mode in ("auto","online"):
            log=Path(__file__).parent/"evidence"/("select-"+mode+"-v30.jsonl")
            rows=list(reach_panel.replay(log))
            self.assertEqual(len(rows),54)
            for local,slots,links,light,full,strict in zip(*(rows[i::6] for i in range(6)),strict=True):
                self.assertEqual(links["slots"],slots["slots"])
                self.assertTrue(links["slots"]>=light["slots"]>=full["slots"]>=strict["slots"])
                for paid in (light,full,strict):
                    self.assertEqual(paid["positions"],local["positions"])
                    self.assertEqual(paid["bytes"],local["bytes"])
                    self.assertEqual(paid["ranks"]+paid["decoded"],local["decoded"])
                    self.assertLessEqual(paid["local_read_bytes"]+paid["slots"]*route_model.RATES[paid["plan"]],
                                         local["local_read_bytes"])
                if local["case"]=="ontology":
                    self.assertLess(50*full["slots"],slots["slots"])
                if local["case"]=="citations":
                    self.assertLess(2*full["local_read_bytes"],local["local_read_bytes"])
