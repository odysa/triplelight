# Additional pre-publication checks

The ordinary collector is pinned to #721. The additional rules in `integrity.py` apply to its normal request path with HTTP draining disabled. They run after standard `gap_pack` validation. They do not reinterpret an answer, grant credit for partial payloads or remove a failed query.

* A successful document must hold at least the minimal JSON envelope and a list of binding objects. Even empty bindings require two braces and commas. HTTP row overflow is diagnosed before inspecting the members, so the lower bound uses one byte per member and the commas there.
* A helper reply supplies its own clock. A client timeout, transport exception or interrupted HTTP oversize read discards it. The HTTP status has to be compatible with the worker's mapping. For example, a 400 cannot mean timeout. A late cgroup OOM supersedes an earlier result, so its remaining fields are allowed to vary.
* A completed process cannot change exit code between a successful poll and reap. A poll while still running returns null. Only complete cgroup ledgers get the additional worker checks. Known per-request increments of each non-resetting memory.events counter plus its worker-ready reading cannot exceed the final counter. No such assertion is made about gauges, I/O accounting or page faults.
* Byte-identical nonempty sample ledgers trigger review with the earlier slot name. A coherent redistribution of distinct same-interface ledgers and their coverage can satisfy these local tests. Use the independent collector-index link for that threat.

The existing `test_replay.py` suite includes generated positive, negative and partial-response fixtures. All primary scope and budget constants remain unchanged.
