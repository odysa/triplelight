"""Independent forward interval checker for simultaneous page-price witnesses."""
from itertools import accumulate

from stream_certificate import require

UNIT = 2**46
SPACE = 496*512
MODES = ("coupled", "fractional", "pages", "joint")


def direct(trace, staged, rounded, cuts, price, budget=SPACE):
    """Evaluate all physically legal continuations by appending each frame."""
    n = len(trace.sizes)
    charge = list(accumulate(cuts, initial=0))
    mass = list(accumulate(trace.sizes[i] for i in trace.order()))
    times = trace.arrival
    best = [0]+[n*UNIT]*n
    count = 0
    for s, size in enumerate(trace.sizes):
        fixed = best[s]+UNIT
        best[s+1] = min(best[s+1], fixed)
        body = size-36
        paid = vacancy = 0
        for j in range(s+1, n):
            a, b = times[j-1], times[j]
            if a > b:
                break
            items = j-s
            width = trace.sizes[j]
            prefix = body+36*items
            before = (body+511)//512+(36*items+511)//512
            body += width-36
            after = (body+511)//512+(36*(items+1)+511)//512
            if (after if staged else before)*512 > budget:
                break
            count += 1
            retained = 512*before if rounded else prefix
            paid += retained*(charge[b]-charge[a])
            vacancy += 2*prefix*(mass[b]-mass[a])+trace.sizes[j-1]**2
            value = fixed+paid+price*(vacancy+prefix**2)
            if staged:
                value += (512*after if rounded else prefix+width)*cuts[b]
                value += price*2*width*(prefix+width)
            if value < best[j+1]:
                best[j+1] = value
    return best[-1] - budget*(sum(cuts)+2*price*sum(trace.sizes)), count


def decode(raw, trace, staged, prior, feasible):
    """Validate every trial and expand only the selected sparse time rates."""
    n = len(trace.sizes)
    lines = iter(raw.splitlines())
    selected = {}
    for mode in MODES:
        samples = []
        for line in lines:
            marker, name, *columns = line.split()
            require(name == mode, "unexpected arm sequence")
            if marker == "best":
                break
            require(marker == "trial", "unknown trial row")
            t, value, runs, calls, p = map(int, columns)
            require(t == len(samples) < 40 and value <= feasible*UNIT
                    and 0 < runs <= n and calls >= 0 and 0 <= p < 1 << 22,
                    "invalid iteration")
            require(t or p == (prior["price"] if mode in ("joint", "coupled") else 0),
                    "different initial rate")
            require(mode in ("joint", "coupled") or p == 0, "unexpected vacancy price")
            samples.append((value, runs, calls, p))
        else:
            raise ValueError("truncated search")
        step, score, rate = map(int, columns[:3])
        require(0 <= step < len(samples) and score == samples[step][0] == max(s[0] for s in samples)
                and samples[step][3] == rate, "wrong maximum")
        cuts = [0]*n
        previous = -1
        for token in columns[3:]:
            index, weight = map(int, token.split("="))
            require(previous < index < n and 0 < weight <= UNIT, "changed support vector")
            cuts[index] = weight
            previous = index
        if mode == "coupled":
            require(len(samples) == 1 and not any(cuts) and score >= prior["value"],
                    "uncoupled or weaker support")
        if mode == "joint":
            require(samples[0][0] == selected["coupled"]["value"], "changed joint seed")
        selected[mode] = dict(value=score, price=rate, cuts=cuts, steps=len(samples),
                              work=sum(s[2] for s in samples), best=step,
                              lower=max(prior["cap"], -(-score//UNIT)))
    require(next(lines, None) is None, "trailing optimization data")
    return selected


def verify(trace, staged, points):
    """Use direct forward pricing, independent of the residue and activation code."""
    evaluated = 0
    for mode, report in points.items():
        value, count = direct(trace, staged, mode != "fractional",
                              report["cuts"], report["price"])
        require(value == report["value"], "different independently priced partition")
        evaluated += count
    return evaluated
