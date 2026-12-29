"""Exact integer kernels. Iterators produce a threshold candidate and a dual certificate."""
from math import isqrt


def schedule(method, h):
    if method == "accelerated":
        H = h+1
        T = (isqrt(1+32*h*H)-1)//2
        return T+int(T*(T+1) < 8*h*H)
    return {"shifted": 2*h*h, "zero": 8*h*h, "trim": 64*h**3}[method]


def nearest(x, d):
    return (2*x+d)//(2*d)


def clip(n, cap):
    return min(cap, max(0, n))


def witness(graph, u, v, mass, bonus):
    load = [min(u[i]+bonus*a, v[i]+bonus*b) for i,(a,b) in enumerate(graph.degrees)]
    return load, mass+2*bonus


def projected(graph, h, method):
    B, bonus = {"shifted": (2*h, h), "zero": (4*h, 4*h),
                "trim": (16*h*h, 16*h*h)}[method]
    nums, caps, free = [], [], []
    for e,(a,b) in enumerate(graph.degrees):
        c, D = min(a,b), max(a,b)
        cap = B*(D+c if method == "shifted" else D)
        start = max(0, B*c-(D-c)) if method == "shifted" else 0
        caps.append(max(1, cap))
        # Store even-head probability regardless of which endpoint costs more.
        nums.append(start if a >= b else cap-start)
        if c and (method != "trim" or D <= 4*h*c):
            free.append(e)
    u, v = [0]*graph.m, [0]*graph.m
    for t in range(1, schedule(method,h)+1):
        score, bits, even, odd = graph.threshold(nums, caps)
        for e in range(graph.m):
            u[e] += even[e]
            v[e] += odd[e]
        for e in free:
            nums[e] = clip(nums[e] - even[e] + odd[e], caps[e])
        yield score, bits, witness(graph, u, v, t, bonus)


def accelerated(graph, h):
    H = h+1
    T = schedule("accelerated", h)
    Q = 4*max(1,graph.m)*(T+2)
    z = [nearest(Q*b, a+b) if a+b else 0 for a,b in graph.degrees]
    free = [i for i,(a,b) in enumerate(graph.degrees) if a*b]
    sums, u, v = ([0]*graph.m for _ in range(3))
    for t in range(1,T+1):
        A = t*(t+1)//2
        length = A*Q
        p = [sums[e]+t*z[e] for e in range(graph.m)]
        even, odd = graph.smooth(p, length, H)
        for e in free:
            a,b = graph.degrees[e]
            denom = 2*H*(a+b)*(t+1)
            z[e] = clip(nearest(denom*z[e] - even[e] + odd[e], denom), Q)
        for e in range(graph.m):
            sums[e] += t*z[e]
            u[e] += (12*even[e])//(Q*(t+1))
            v[e] += (12*odd[e])//(Q*(t+1))
        score, bits, _, _ = graph.threshold(sums, length, 4*H)
        yield score, bits, witness(graph, u, v, 12*A, 12*H)


def certified(score, proof, h):
    loads, scale = proof
    return h*score*scale <= (h+1)*sum(loads)


def solve(graph, h, method="accelerated", full=False):
    """Schedule is a proven cap. Stop early only with a checkable bound."""
    cap = schedule(method, h)
    start = ([int(a < b) for a,b in graph.degrees], [0]*graph.m, [1]*graph.m)
    incumbent, bits = min((graph.score(x), x) for x in start)
    proof = [min(a,b) for a,b in graph.degrees], 2
    rounds = 0
    if full or not certified(incumbent, proof, h):
        run = accelerated(graph,h) if method == "accelerated" else projected(graph,h,method)
        best_threshold = None
        for rounds, (score, trial, lower) in enumerate(run, 1):
            if score < incumbent:
                incumbent, bits = score, trial
            if best_threshold is None or score < best_threshold:
                best_threshold = score
            if sum(lower[0])*proof[1] > sum(proof[0])*lower[1]:
                proof = lower
            if rounds == cap:
                target = score if method == "accelerated" else best_threshold
                if method == "accelerated":
                    H = h+1
                    mass = 12*cap*(cap+1)//2
                    terminal = (2*H-1)*mass*target <= 2*H*sum(lower[0])
                else:
                    terminal = cap*target <= sum(lower[0])
                if not terminal or not certified(target, lower, h):
                    raise ArithmeticError("terminal proof failed")
            if not full and certified(incumbent, proof, h):
                break
    return dict(h=h, method=method, rounds=rounds, cap=cap, score=incumbent,
                even_head=bits, charge=proof[0], scale=proof[1])
