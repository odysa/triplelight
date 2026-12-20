"""Acceleration with untrusted native proposals. Check each cut in Python."""

from array import array
from collections import deque
import subprocess
import sys


def verify(graph, source, sink, proposal):
    """Check a feasible integral flow, then extract its canonical residual cut."""
    if len(proposal) * 2 != len(graph.to):
        raise ValueError("wrong flow size")
    balance = [0] * len(graph.edges)
    for j, amount in enumerate(proposal):
        e = 2 * j
        if type(amount) is not int or not 0 <= amount <= graph.capacity[e] or graph.capacity[e + 1]:
            raise ValueError("flow outside capacity")
        balance[graph.to[e + 1]] -= amount
        balance[graph.to[e]] += amount
    value = balance[sink]
    balance[sink] -= value
    balance[source] += value
    if any(balance) or value < 0:
        raise ValueError("flow violates conservation")
    seen = [False] * len(balance)
    seen[source] = True
    queue = deque([source])
    while queue:
        for e in graph.edges[queue.popleft()]:
            v = graph.to[e]
            if seen[v]:
                continue
            sent = proposal[e // 2]
            if sent if e % 2 else graph.capacity[e] - sent:
                seen[v] = True
                queue.append(v)
    if seen[sink]:
        raise ValueError("augmenting path remains")
    capacity = sum(
        graph.capacity[i]
        for i in range(0, len(graph.to), 2)
        if seen[graph.to[i + 1]] and not seen[graph.to[i]]
    )
    if value != capacity:
        raise ArithmeticError("cut and flow disagree")
    return value, seen


class Checked:
    def __init__(self, executable):
        self.executable = executable

    def __call__(self, graph, source, sink):
        data = array("Q", [len(graph.edges), source, sink])
        if data.itemsize != 8:
            raise RuntimeError("need 64-bit words")
        for i in range(0, len(graph.to), 2):
            data.extend((graph.to[i + 1], graph.to[i], graph.capacity[i]))
        if sys.byteorder != "little":
            data.byteswap()
        answer = subprocess.run([self.executable], input=data.tobytes(), check=True, stdout=subprocess.PIPE)
        flow = array("Q")
        flow.frombytes(answer.stdout)
        if sys.byteorder != "little":
            flow.byteswap()
        return verify(graph, source, sink, flow)
