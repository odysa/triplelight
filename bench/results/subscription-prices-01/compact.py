"""Compress schedule columns by logical equality on their exact optimum faces."""

from collections import Counter


def groups(profile):
    _, fixed, when = profile
    optional = when.keys() - fixed
    # Two equivalent hits force exactly the same hits in their own column.
    # A representative key belongs to only one column.
    root = {}
    for j in sorted(optional):
        if j not in root:
            for i in when[j]:
                if i not in fixed and j in when[i]:
                    assert when[i] == when[j]
                    root[i] = j
    assert root.keys() == optional
    return root


def matrix(problem, profile):
    _, fixed, when = profile
    root = groups(profile)
    requires = {
        (root[j], root[i])
        for j in root
        for i in when[j]
        if i not in fixed and root[j] != root[i]
    }
    left = [Counter() for _ in problem.batches]
    right = [problem.slots for _ in problem.batches]
    for j in fixed:
        for cut in problem.span(j):
            right[cut] -= 1
    for j, k in root.items():
        for cut in problem.span(j):
            left[cut][k] += 1
    return left, right, requires
