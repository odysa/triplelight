# Which adjacency lists does an exact join aggregate need?

A predicate stored once as a binary relation can support a join count without enumerating every joined tuple. Suppose fixing its central edge (i,j) leaves aᵢ independent choices of a private left leaf and bⱼ independent choices of a private right leaf. That edge contributes aᵢbⱼ to the bag count. When these messages vary among vertices of the same degree, degrees alone may hide which large contributions coincide.

Assume the named degrees and the exact **joint table** of edge counts by endpoint degree are already available. Choose some complete row and column lists before reading any of them. Will those lists determine the score on **every** relation consistent with the summary? If so, how little can we buy?

This source artifact answers those questions for a static model. It includes mathematical proofs and synthetic checks. It does not measure the cost to build or store the table, read physical pages, evaluate a general SPARQL query or run a server.

## Guide

| Question | Result and source |
|---|---|
| Does a given purchase suffice? | [Decision and reconstruction](PROOF.md) reduce the problem to four-position switches. A failed plan has two binary realizations with identical purchased lists and different scores. The weights can take values in an additive abelian group. |
| How local can the witnesses be? | [Short expressions](EXTENSIONS.md) give at most N − 2 signed unit trades for a difference on N > 0 changed positions. All terms stay within changed blocks and changed vertices. A family requiring N − 2k terms for N = 2k² makes the leading constant sharp. |
| Can we price a plan without enumerating every rectangle? | [Product separation](PROOF.md) takes one pass over message groups and partial blocks. [General separation](EXTENSIONS.md) handles arbitrary scores and small bilinear representations. Each procedure finds the least fractional mass of a conflict, if any exist. Mass below one signals a violation. |
| How difficult is finding the cheapest plan? | [Three-terminal cut reduction](HARDNESS.md) proves NP-hardness even for degree prices, three row labels, two column labels and half-full partial blocks. A classical split-cover rounding bound gives factor two with an optimal fractional solution. A sequence of realizable tables approaches this gap. |
| Can one switch between completions with the purchased answers held fixed? | [Fixed-transcript counterexample and prior work](CONTEXT.md) give two possible completions with no such switch. A formal sum of individually realizable switches still suffices for static determination. |

For example, take two rows and two columns, each with degree one. The only joint block has two edges. Row messages (1,2) and column messages (1,3) yield scores 7 and 5 on the two matchings. Either one named row or one named column determines which matching is present. When both row messages coincide, the column degrees already determine the score.

The physical design question is separate. Paying a list's degree charges every incidence in that list, including incidences seen from both sides. It is an additive price model. A plan with a smaller abstract price can involve more seeks or page reads. No empirical speedup follows from the proofs.

## Replay

Use a clean copy with LF line endings. The scripts use only the standard library. Run from this directory under CPython 3.12 or 3.14. They generate their own finite examples and require no graph files or network access.

~~~sh
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror tests.py --full
python3.14 -IBS -Werror tests.py --full
~~~

[tests.py](tests.py) verifies [SHA256SUMS](SHA256SUMS) before and after each run. For an independently retained digest of the manifest, append `--pin DIGEST`. Authenticate any untrusted runner separately. The inventory includes every regular source file in this directory except the manifest. Keep output captures outside the directory. To inspect individual checks use `--help` or select a single suite, for example `--suite posterior`.

The **original** [verify.py](verify.py) checks the first 4N construction. Its full enumeration has completed on CPython 3.12 and 3.14. The original verification scripts are preserved byte for byte. To compare JSON totals and require successful exit under both interpreters, run the following.

~~~sh
python3.12 -IBS -Werror - <<'EOF'
from subprocess import check_output
def full(python):
    return check_output([python, "-IBS", "-Werror", "verify.py", "--full"])
one = full("python3.12")
if one != full("python3.14"):
    raise SystemExit("Totals differ")
print(one.decode("ascii"), end="")
EOF
~~~

The default runner checks known totals on the first three grids. The `--full` flag adds 3×5 and 4×4 with ordinary classes, plus 4×4 with parity-refined classes, **only for the original 4N construction**. On those larger grids the original checker verifies every signed expression and admissible switch set directly. It prints the totals computed during replay. No larger-grid totals are hardcoded.

### What the checks cover

| Suite | Independent control and finite scope |
|---|---|
| `walks` | [walks.py](walks.py) counts directed and bag-union walks by enumerating the three-edge join and by weighting the middle edge. Two graphs with the same named degrees and joint table give counts (2,9) and (1,8). A single loop gives (1,4). |
| `original` | [verify.py](verify.py) enumerates binary matrices, groups them by named margins and joint table, and compares predicted trades with actual differences. It checks 12, 264 and 4,560 pairs on 2×3, 3×3 and 3×4. Compatible purchase masks are counted combinatorially. |
| `short33`, `short34`, `short34split` | [short.py](short.py) checks the separate N − 2 construction against observed binary pairs. It emits 312 terms for 264 pairs, 6,148 for 4,560, and 1,776 for 1,504 with parity refinement. |
| `tight` | [short.py](short.py) also constructs the lower-bound family for k = 2 through 5. The score gap and expression lengths agree at 4, 12, 24 and 40. This check uses the proved admissibility criterion for the large constructed blocks. |
| `group`, `groupsplit` | [groups.py](groups.py) actually groups completions by purchased answers for a fixed score in ℤ/6 × ℤ/3. Among 6,272 ordinary and 4,864 refined family–mask pairs with multiple original completions, 448 and 120 purchases fail determination as predicted. |
| `posterior` | [posterior.py](posterior.py) checks the 20 observed leaves, two completions, eight changed positions and four individually realizable terms in the disconnected example. |
| `product` | [separate.py](separate.py) checks fractional separation, refusal of infeasible fractions and rounding against explicit conflicts on 700 synthetic supports. It accepts supplied exact fractions and integer prices and contains no LP solver. |
| `general` | [separate_check.py](separate_check.py) compares minimum conflict masses with full rectangle enumeration on 96 patterns each for a score modulo six, a scalar dot product and a vector of products. Both separation suites include abstract slack patterns without requiring realizability. |
| `hard` | [check.py](check.py) tests the decision criterion against direct transcripts in tiny balanced examples. Separately it validates the padded class table and compares canonical purchase optima with edge-deletion search on 67 terminal-cut instances under both price models. |

[Context and citations](CONTEXT.md) explain the relationship to earlier work. The proofs specify the guarantees. The finite checks are intended to expose mistakes in the constructions.
