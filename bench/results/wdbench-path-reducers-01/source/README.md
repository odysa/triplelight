# Recover the source used for the timings

Run from the root of a full clone with Python 3.12 or later and Git. Both the
historical baseline and the subsequent release commit must be available.
The original trial commit itself is unnecessary.

```sh
p=bench/results/wdbench-path-reducers-01
python3.12 -IBS -Werror "$p/source/restore.py" --patch /tmp/wd-trial.patch
git worktree add --detach /tmp/wd-trial d94f7a5afe4982f8903a14f231c12c4370e32341
git -C /tmp/wd-trial apply --index /tmp/wd-trial.patch
git -C /tmp/wd-trial write-tree
```

Use new paths for the patch and the worktree. The expected tree ID is
`57da17ce7b6f45d97787eca0765a8d13c164d42f`. Omit `--patch` for a read-only
check. The recovery tool uses a temporary index and a temporary object
directory. It reads 17 paths from release commit
`9591f562641cb6a94aff158ff98849a77e05f57b`, applies the archived reverse delta,
checks the entire trial tree, and checks a second application of the
exported patch to the historical baseline. This recovers source contents
and file modes. It does not produce the original binary.

The measured code predates the final cancellation and trace checks. A
request cancelled during a final empty storage lookup could return an
empty raw-ID result. A declined power attempt could be invisible in the
trace, and unwinding during a quota refusal could omit work from phase
totals. The experiment measures end-to-end request durations. Its
timed calls used successful results without tracing. The diagnostic
runs confirm completed reductions on their assigned cases. An absent
trace on this build cannot establish that no work was attempted.

Use this snapshot only to investigate the recorded experiment. See the
[current operator checks](../../../vldb/path-reducers/README.md) for the
revised implementation. Time the revised build separately.
