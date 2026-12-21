"""Quadratic independent interval verification for small page schedules."""
from itertools import accumulate

from stream_certificate import require

BUDGET = 496*512
SCALE = 2**46


def direct(trace, tax, staged, prices, budget=BUDGET):
    """Walk starts backwards for every end. Compare physical and virtual capacities."""
    times = trace.arrival
    payload = [n-36 for n in trace.sizes]
    width = payload if tax else trace.sizes
    arrivals = list(accumulate(width[i]+tax for i in trace.order()))
    by_rank = [arrivals[t] for t in times]
    cap = [0]
    virtual = [0]
    tables = {p: [0] for p in prices}
    for end, final in enumerate(width):
        debit = final if staged else 0
        cap.append(cap[-1]+1)
        virtual.append(virtual[-1]+1)
        for table in tables.values():
            table.append(table[-1]+SCALE)
        waiting = fees = 0
        retained = tax
        bodies = payload[end] if staged else 0
        for start in range(end-1, -1, -1):
            retained += width[start]
            if times[start] > times[start+1] or retained+debit > budget:
                break
            virtual[-1] = min(virtual[-1], virtual[start]+1)
            bodies += payload[start]
            directory = 36*(end-start+int(staged))
            if ((directory+511)//512+(bodies+511)//512)*512 <= budget:
                cap[-1] = min(cap[-1], cap[start]+1)
            x = width[start]
            distance = by_rank[end]-by_rank[start]
            waiting += x*distance
            fees += x*(x+2*tax)
            energy = (2*(waiting+tax*distance) + fees+tax*tax + retained**2
                      + 2*(final+tax+retained)*debit)
            for p, table in tables.items():
                table[-1] = min(table[-1], table[start]+SCALE+p*energy)
    mass = sum(width)+tax*len(width)
    scores = {p: table[-1]-2*p*budget*mass for p, table in tables.items()}
    return cap[-1], virtual[-1], mass, scores


def verify(trace, model):
    for (tax, staged), row in model.items():
        p = row["price"]
        cap, virtual, mass, scores = direct(trace, tax, staged, {p, p+1, max(p-1, 0)})
        require((cap, virtual, mass) == (row["cap"], row["virtual"], row["mass"]),
                "different per-run feasibility or mass")
        require(scores[p] == max(scores.values()) == row["value"],
                "incorrect integer dual optimum")
        require(max(cap, -(-scores[p]//SCALE)) == row["lower"], "wrong final bound")
