// FIFO graph witnesses and a deliberately incorrect answer-cache control.
// A value of zero encodes end of posting. All graph vertices are positive.
import { Q, Reference, certificate, examples, replay, verify } from "./saturation_reference.mjs";

const small = {
    goals: [[1, 6], [2, 7], [1, 7], [2, 6]],
    edges: [
        [1, 3], [1, 4], [2, 3], [2, 5], [3, 9], [3, 10],
        [4, 6], [5, 7], [8, 6], [8, 7],
    ],
    watch: "0/3/9",
};

const split = {
    goals: [[3, 8], [4, 9], [3, 9], [4, 8]],
    edges: [
        [3, 5], [4, 5], [5, 11], [5, 12], [5, 13], [5, 14],
        [6, 8], [7, 9], [10, 8], [10, 9], [1, 6], [2, 6], [1, 7],
    ],
    watch: "0/5/13",
};
const direct = {...split, edges: [...split.edges, [3, 6], [4, 7]]};
const delayed = {...split, edges: [...split.edges, [3, 15], [15, 6], [4, 16], [16, 7]]};

const positive = {
    goals: [[22, 8], [3, 14], [22, 14], [3, 8]],
    edges: [
        [22, 5], [22, 6], [3, 5], [3, 7], [5, 11], [5, 12], [5, 13], [5, 14],
        [6, 8], [10, 8], [10, 14], [1, 6], [2, 6], [1, 5],
        ...Array.from({length: 7}, (_, i) => [15 + i, 5]),
    ],
    watch: "0/5/13",
};

// Independent reachability by fixed point, including only nonempty walks.
function truth({edges, goals}) {
    return goals.filter(([s, target]) => {
        const seen = new Set();
        let before;
        do {
            before = seen.size;
            for (const [u, v] of edges) if (u === s || seen.has(u)) seen.add(v);
        } while (seen.size > before);
        return seen.has(target);
    });
}

const trace = ["case bid source target fnode fprev rnode rprev ticks increments reserve activate move fresh saturated fvalue rvalue".split(" ")];

function graph(name, data, meeting = false, broken = false) {
    const {edges, goals} = data;
    const t = new Reference(2, Q);
    const roots = [new Map(), new Map()];
    const cells = new Map(), values = new Map();
    const watch = [], accepted = [];
    let reads = 0, bids = 0;
    const cursor = (side, root) => {
        const map = roots[side];
        if (!map.has(root)) {
            map.set(root, {side, root, queue: [root], seen: new Set(), prev: 0});
        }
        return map.get(root);
    };
    const select = c => {
        if (!c.head) {
            c.key = [c.side, c.queue[0], c.prev].join("/");
            if (!cells.has(c.key)) cells.set(c.key, t.fresh(c.side));
            c.head = t.expose(cells.get(c.key));
        }
        return c.head;
    };
    const take = (c, bid) => {
        if (!(bid.deliveries & (1 << c.side))) return -1;
        const h = c.head;
        const fresh = !values.has(c.key);
        const saturated = t.saturated(h.position);
        if (saturated) bid.saturated |= 1 << c.side;
        if (fresh) {
            bid.fresh |= 1 << c.side;
            if (broken && saturated) {
                values.set(c.key, 0);
            } else {
                const next = edges.filter(e => e[c.side] === c.queue[0])
                    .map(e => e[1 - c.side]).filter(x => x > c.prev);
                values.set(c.key, next.length ? Math.min(...next) : 0);
                reads++;
            }
        }
        const x = values.get(c.key);
        if (c.key === data.watch) {
            watch.push([bids, x, bid.ticks, h.share, h.paid, t.target(h), h.position.claim,
                Number(saturated), Number(fresh)]);
        }
        if (x === 0) {
            c.queue.shift();
            c.prev = 0;
        } else {
            c.prev = x;
            if (!c.seen.has(x) && x !== c.root) c.queue.push(x);
            c.seen.add(x);
        }
        c.head = null;
        return x;
    };
    const proved = (f, r) => f.seen.has(r.root) || r.seen.has(f.root)
        || (meeting && Array.from(f.seen).some(x => r.seen.has(x)));
    for (const [s, d] of goals) {
        const f = cursor(0, s), r = cursor(1, d);
        while (!proved(f, r) && f.queue.length && r.queue.length) {
            const bid = {...t.bid(select(f), select(r)), fresh: 0, saturated: 0};
            const row = [name, ++bids, s, d, f.queue[0], f.prev, r.queue[0], r.prev,
                bid.ticks, bid.steps.join(","), bid.reserves, bid.activations, bid.deliveries];
            const x = take(f, bid), y = take(r, bid);
            trace.push([...row, bid.fresh, bid.saturated, x, y]);
        }
        if (proved(f, r)) accepted.push([s, d]);
    }
    const expected = truth(data);
    verify(t.positions.every(p => p.copies.length <= 2), "unexpected copy count");
    verify(t.reads === values.size && t.reads === reads + Number(broken), "wrong read count");
    if (broken) {
        verify(JSON.stringify(accepted) === "[[22,8],[3,14]]"
            && JSON.stringify(expected) === "[[22,8],[3,14],[22,14]]", "negative control disappeared");
    } else {
        verify(JSON.stringify(accepted) === JSON.stringify(expected), "incorrect answer");
    }
    // A local service certificate alone cannot detect the broken graph reply.
    const audit = certificate(t);
    verify(!audit.failures.length, "local credit");
    if (name === "early") {
        verify(t.firstAtSaturation === 0 && !watch[0][7], "early meeting should prevent the split");
    } else {
        const [first, reuse] = watch;
        verify(watch.length === 2 && first[7] && first[8] && first[4] > 0 && first[6] === Q
            && !reuse[8] && !reuse[2] && reuse[1] === first[1], "unread saturation");
        if (name === "small") verify(first[4] === first[5], "expected personal tie");
        else verify(first[4] < first[5], "expected strictly early delivery");
    }
    const [, , events, steps, , activations, saturations, first, saturated] = t.counters();
    return {name, accepted, bids, reads, events, steps, activations, saturations, first, saturated,
        checks: audit.checks, watch};
}

// Use exact square inequalities at the native endpoint. In particular,
// ceil(Q*sqrt(m)) may need 33 bits even though both balances fit u32.
function maximum() {
    const m = 2n ** 32n - 1n;
    const q = BigInt(Q);
    const up = z => {
        let lo = 0n, hi = z;
        while (lo < hi) {
            const x = (lo + hi) / 2n;
            if (x * x * m < z * z) lo = x + 1n;
            else hi = x;
        }
        return lo;
    };
    const activation = up(m * q) - q;
    const full = up(q);
    const unclaimed = up((m - 1n) * q);
    verify(activation === 4294901760n && full === 2n && unclaimed === m, "max width");
    verify(up(q - 1n) === 1n, "positive contributors at maximum width");
    let previous = unclaimed;
    for (let f = 0n; f <= q; ++f) {
        const target = up((m - 1n) * q + f) - f;
        verify(target >= activation && target <= previous && target - activation <= q - f,
            "nonmonotone saturation");
        previous = target;
    }
    return {width: Number(m), activation: Number(activation), full: Number(full),
        unclaimed: Number(unclaimed), claims: Q + 1};
}

const cases = [
    graph("small", small), graph("paired", direct), graph("meeting", delayed, true),
    graph("early", direct, true), graph("positive", positive), graph("bad-cache", positive, false, true),
];
const report = {maximum: maximum(), examples: examples(), matrix: replay(), cases};
verify(report.matrix.signature === "0a2e0adf272e836d", "bid fingerprint changed");
if (process.argv.length === 2) console.log(JSON.stringify(report, null, 2));
else {
    verify(process.argv.length === 3 && process.argv[2] === "--trace", "expected --trace");
    console.log(trace.map(row => row.join("\t")).join("\n"));
}
