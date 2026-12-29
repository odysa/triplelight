# What can the path-based cycle search skip?

The query `?x (:p|:q)+ ?x` asks which vertices can return to themselves after at least one step. Seeing a previously visited vertex can prove that an entire group belongs together. Once the current search has only one unresolved group, its remaining work is to find *new* vertices and protect a possible singleton loop.

**G** implements Gabow's path-based search. **K** uses Tarjan lowlinks. In the ordered successor model, G preserves the answer and needs at most as many adjacency probes as K. On some graphs the ratio grows linearly with the number of candidates. On others the two searches make exactly the same probes. Both can still need quadratically many probes.

* [Probe bounds](PROBES.md) give the comparison proof, sharp leading constants in the model, a bidirectional lower bound and a rank-order counterexample.
* [Space and admission](SPACE.md) account for the unresolved vertices and both bit stacks, with examples where each layout uses less space.
* [Archived sources](../path-union-gabow-source-01/README.md) and [measured results](../path-union-gabow-01/RESULTS.md) document the two builds and the separate experiments. Probe counts alone cannot predict latency.

## Scope

The builds use `TL_PATH_UNION=sparse` in **different source trees**. Both cache the policy per process and leave the experiment off by default. The relevant physical path has one entirely unbound input row, the same column at both ends, and one-or-more steps over a forward alternative. An outer inverse of the whole diagonal can be removed. Single links, nullable closure and mixed directions use other paths.

Compilation keeps the first occurrence of each known forward predicate, up to eight. The model starts with those ordered arms and immutable, sorted successor lists. Integer labels represent relative term-ID order only. An empty union has no positive answers.

## Why it works

Every vertex of a closed walk occurs both as a subject and as an object. Intersect the two union domains, sort the IDs, then work with their zero-based ranks. Restricting the graph to these candidates preserves every cycle. A rank qualifies exactly when its strongly connected component (SCC) has multiple vertices or it has a self-loop.

Begin a depth-first search (DFS) at the smallest fresh rank `r`. Smaller ranks have already closed. Keep unresolved vertices in discovery order in an **active** array. Two increasing subsequences of its slots mark live DFS calls and candidate component roots.

1. Append a fresh vertex, push its slot on both stacks and start seeking at rank `r`. Descend on the next fresh neighbor. Record a self-loop. Ignore a finished vertex. For an edge to another active slot `j`, pop candidate roots strictly above `j`.
2. On exhaustion, pop the DFS call. If its slot is the top root, pop that root and close the active suffix beginning there. Discard only a singleton lacking a loop.
3. On return, resume the parent at **child rank plus one**. The incoming tree edge was the last neighbor it consumed. Save the rank before removing slots. This replaces every suspended cursor with one current cursor.

Root candidates lie on the path and partition the active array into consecutive strongly connected blocks. Each earlier block reaches each later one via tree edges. Discovery adds a singleton. An edge from the current block to an earlier block completes a circuit through all intervening blocks, exactly justifying the root pops. A nonroot return keeps its block intact. At a root return, the suffix has finished scanning. Any edge back to an earlier active block would have merged it. Any fresh target would have caused descent. Previously closed components cannot lead back to still-open or fresh vertices by induction. Thus the suffix is a maximal SCC.

**The skip rule.** With top root at slot zero, all active vertices already form one block. Old targets cannot merge anything. Keep the first bound `r` to catch the tree root's possible singleton loop. At any larger bound jump to the next fresh rank. A seek from there may still return an old vertex above the bound. Consume the hit and continue. Any nonroot in this one block already lies on a cycle, so missing its loop is harmless.

## Three ways to break the search

Consider the last edge of `0→1→0` and `0→2→1`. The call for 1 has returned.

```text
slot                 0   1   2
active rank          0   1   2
live call            •       •
candidate root       •       •     before 2→1
candidate root       •             after  2→1
```

Looking up targets only among live calls loses 2. Skipping the tree root itself loses the answer on a lone loop. Resuming by **slot** instead of rank loses the cycle in `0→3, 1→4, 2→0, 3→{1,2}`. ID 4 is outside the candidate domain. Rank 1 returns from slot 2, so the next bound must be 2. Starting at 3 misses the edge to 2.

**Order matters too.** Visit surviving ranks in increasing order for each arm in expression order. The first arm with any outgoing edge claims that subject. The final arm takes the remainder. For arms `{2→3}` and `{1→2,2→1}`, ranks 1 and 2 survive but 2 comes first even though 3 lies outside the domain. This preserves the surrounding operator's first-subject order. It confers no general SPARQL ordering guarantee.

## Reproduce offline

From this directory use CPython 3.12 or 3.14 with the standard library. The second command also checks all 32 fan rows in the optional companion table.

```sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh --probes ../path-union-gabow-01/probes.tsv
```

The verifier checks nine file digests and regenerates [the report](report.json). [The G model](pathbits.py) is compared to [full-graph positive Warshall closure and an independent recursive K](checks.py). Checks include all 66,067 induced digraphs through four ranks with outside stubs, all 261 ordered two-arm inputs through two vertices, 256 seeded cases and the three broken variants. There are 11,752 strict logical reductions in the stubbed family. [Further checks](access.py) exercise the cost formulas and alternative graphs. These small synthetic tests cover the mathematical model. They do not run Rust, storage, a SPARQL parser or a benchmark.
