"""Negative fan reference. Integer transitions use a list index as the shared key."""
from pathlib import Path
from math import isqrt
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clock import Clock



def reference(n, suffix=41, ticks=65536):
    if n==1:
        k = suffix + 2
        return k, k, 0, 0, k, k * ticks
    model = Clock(n, ticks)
    rev,ties,free,steps,activated,time = [0]*6
    right = None
    for root in range(n):
        for i in range(suffix + 2):
            key = (root,i) if i < 2 else (n,i)
            left = model.expose(0,key)
            while not left.done:
                if right is None:
                    right = model.expose(1,rev)
                start=time
                while True:
                    event=model.step(left,right)
                    steps+=1
                    time+=event.ticks
                    activated+=event.activations.bit_count()
                    if event.deliveries: break
                ties+=event.deliveries==3
                free+=time==start
                if right.done:
                    rev+=1
                    right=None
    return rev,ties,free,activated,steps,time

def verify_limit():
    for ticks in (64, 65, 103, 65536):
        for n in (2, 3, 4, 5, 9, 10, 16, 25):
            h = isqrt(n * ticks**2 - 1) + 1
            for suffix in (1, 3, 41, 127):
                replies, _, _, activated, _, spent = reference(n, suffix, ticks)
                expected = 2 * n * ticks + suffix * h
                if (replies, activated, spent) != (expected // ticks, suffix, expected):
                    raise AssertionError((n, suffix, ticks, replies, activated, spent))
                reverse = replies + 1 + replies % 2
                for j in range(1, n + 1):
                    forward = 2 * n + j * suffix
                    opt = min(forward, reverse)
                    # Exact test of cost/opt <= 1 + sqrt(n) + 1/ticks.
                    gap = (forward + replies - opt) * ticks - opt
                    if gap > 0 and gap**2 > n * (ticks * opt)**2:
                        raise AssertionError((n, suffix, ticks, j))


if __name__ == "__main__":
    verify_limit()
    for n in (1, 2, 3, 4, 5, 6, 9, 12, 16, 25):
        print((n, *reference(n)))
