// Independent model. Keep full reserve histories and every copy payment.
// The compact clock uses parent sums, tagged residuals and no per-bid history.
// The certificate checks every local comparator subset size. It assumes
// the two offered copies obey the coverage rule.

function verify(ok, reason) {
    if (!ok) throw new Error(reason);
}

const Q = 65536;
const DONE = 4294967295;

class Reference {
    constructor(width, ticks, clip = 7) {
        // This replay uses small widths so both squares are exact integers in
        // Number. The maximum native width is checked separately with BigInt.
        verify(width >= 2 && width <= 256 && ticks >= 64 && ticks <= Q, "unsupported replay");
        this.m = width;
        this.q = ticks;
        this.clip = clip;
        this.limit = this.up(width * ticks) - ticks;
        this.positions = [];
        this.steps = 0;
        this.reads = 0;
        this.exposures = 0;
        this.deliveries = 0;
        this.elapsed = 0;
        this.saturatedDeliveries = 0;
        this.zeroSteps = 0;
        this.untouched = 0;
        this.firstAtSaturation = 0;
        this.overlaps = [];
    }

    up(z) {
        let guess = Math.ceil(z / Math.sqrt(this.m));
        while (guess * guess * this.m < z * z) ++guess;
        while (guess > 0 && (guess - 1) ** 2 * this.m >= z * z) --guess;
        return guess;
    }

    extra(position) {
        return this.up((this.m - 1) * this.q + position.claim) - position.claim;
    }

    fresh(side) {
        const p = {
            side, reserve: this.q, charged: 0, active: false, claim: 0,
            copies: [], deliveries: 0, links: [],
        };
        this.positions.push(p);
        return p;
    }

    expose(position) {
        const h = {
            position, number: position.copies.length, done: false,
            share: 0, paid: 0, history: [],
        };
        position.copies.push(h);
        ++this.exposures;
        return h;
    }

    heavy(h) {
        return h.share > this.q - this.clip;
    }

    clipped(p) {
        return p.copies.some(h => this.heavy(h));
    }

    target(h) {
        const mass = this.clipped(h.position)
            ? this.heavy(h) ? 0 : this.q
            : this.q - h.share;
        return this.up(mass);
    }

    saturated(p) {
        return p.active && p.charged === this.extra(p);
    }

    quote(h) {
        if (h.done) return DONE;
        const p = h.position;
        if (p.reserve) return p.reserve;
        const until = (p.active ? this.extra(p) : this.limit) - p.charged;
        return Math.min(this.target(h) - h.paid, until);
    }

    bid(x, y) {
        verify(!x.done && !y.done && x.position.side === 0 && y.position.side === 1, "bad bid");
        const pair = [x, y];
        const result = { ticks: 0, steps: [], reserves: 0, activations: 0, deliveries: 0 };
        for (;;) {
            const dt = Math.min(this.quote(x), this.quote(y));
            verify(dt >= 0 && result.steps.length < 5, "no progress");
            const during = pair.map(h => h.position.reserve > 0);
            const frame = { dt, pair, during, owner: null };
            const overlap = during.every(Boolean);
            if (overlap) {
                verify(dt > 0, "empty overlap");
                this.overlaps.push(frame);
            }
            for (const h of pair) {
                const p = h.position;
                if (dt) h.history.push(frame);
                if (overlap) p.links.push(frame);
                if (during[p.side]) {
                    result.reserves |= 1 << p.side;
                    h.share += dt;
                    p.reserve -= dt;
                } else {
                    h.paid += dt;
                    p.charged += dt;
                }
            }
            // Serial role order establishes first ownership on activation ties.
            for (const h of pair) {
                const p = h.position;
                if (!p.active && p.charged === this.limit) {
                    p.active = true;
                    result.activations |= 1 << p.side;
                    for (const edge of p.links) {
                        if (edge.owner === null) {
                            edge.owner = p;
                            p.claim += edge.dt;
                        }
                    }
                }
            }
            for (const h of pair) {
                const p = h.position;
                verify(p.claim <= this.q && p.charged <= this.extra(p), "position overspend");
                verify(h.share + h.paid <= this.q, "copy overspend");
                if (this.quote(h) === 0) {
                    const first = p.deliveries === 0;
                    if (first) ++this.reads;
                    if (this.saturated(p)) {
                        ++this.saturatedDeliveries;
                        if (first) {
                            const maximum = this.up(this.q);
                            verify(dt > 0 && h.paid > 0, "first saturation without payment");
                            verify(this.limit <= p.copies.length * (maximum - 1) + 1,
                                "too few copies for first saturation");
                            verify(p.copies.filter(c => c.share > 0).length >= 2, "unsplit first saturation");
                            ++this.firstAtSaturation;
                        }
                    }
                    if (h.paid + h.share === 0) {
                        verify(!first && this.saturated(p), "untouched first read");
                        ++this.untouched;
                    }
                    if (first && dt === 0) verify(this.heavy(h), "unexpected free first read");
                    ++p.deliveries;
                    ++this.deliveries;
                    h.done = true;
                    result.deliveries |= 1 << p.side;
                }
                verify(p.deliveries < this.m || this.saturated(p), "late saturation");
                if (p.deliveries) {
                    const charged = p.charged + p.claim;
                    const mass = (Math.min(p.deliveries, this.m) - 1) * this.q + p.claim;
                    verify(charged ** 2 * this.m >= mass ** 2, "insufficient charge");
                }
            }
            ++this.steps;
            if (dt === 0) ++this.zeroSteps;
            result.steps.push(dt);
            this.elapsed += dt;
            result.ticks += dt;
            verify(result.ticks <= this.q, "bid overspend");
            if (result.deliveries) return result;
            verify(dt > 0, "stalled");
        }
    }

    counters() {
        const positions = this.positions;
        const count = f => positions.filter(f).length;
        const durations = frames => frames.reduce((total, e) => total + e.dt, 0);
        const splits = count(p => !p.reserve && this.clipped(p) && !p.copies.some(h => h.share === this.q));
        const saturated = count(p => this.saturated(p));
        const replays = this.saturatedDeliveries - saturated;
        verify(this.firstAtSaturation <= saturated && this.untouched <= replays,
            "inconsistent saturated deliveries");
        verify(this.zeroSteps <= replays + splits && this.untouched <= 2 * this.zeroSteps,
            "inconsistent zero bids");
        return [
            positions.length, this.exposures, this.deliveries, this.steps,
            count(p => !p.reserve), count(p => p.active), saturated,
            this.firstAtSaturation, this.saturatedDeliveries,
            splits,
            this.overlaps.length, durations(this.overlaps),
            durations(this.overlaps.filter(e => e.owner !== null)),
            this.zeroSteps, this.untouched, this.elapsed,
        ];
    }
}

// Exact sign of a + b sqrt(m). The replay checks safety of every coefficient
// before squaring with BigInt. No tolerance enters the certificate.
function sign(m, a, b) {
    verify(Number.isSafeInteger(a) && Number.isSafeInteger(b), "oversize coefficient");
    if (!a) return Math.sign(b);
    if (!b || Math.sign(a) === Math.sign(b)) return Math.sign(a);
    const x = BigInt(a) ** 2n;
    const y = BigInt(b) ** 2n * BigInt(m);
    return x === y ? 0 : x > y ? Math.sign(a) : Math.sign(b);
}

// Multiply by sqrt(m) for distinct keys and sqrt(m)+j-1 for constant
// rates. Keep unscaled tick units for the delivery rates.
function coefficients(m, q, j) {
    if (j === 1) {
        return {
            buy: [m * q, q + 1], deliver: [0, q],
            rate: (e, s) => e.during[s] && !e.pair[s].position.active ? [0, 1] : [1, 0],
        };
    }
    if (j === m || (j - 1) ** 2 > m) {
        return {
            buy: [q + 1, q], deliver: [q, 0],
            rate: (e, s) => !e.during[s] || e.owner === e.pair[s].position ? [0, 1] : [1, 0],
        };
    }
    return {
        buy: [(q + 1) * (j - 1) + m * q, q * j + 1], deliver: [q * (j - 1), q],
        rate: () => [0, j],
    };
}

// For a fixed comparator count b, the greatest b credit losses give the
// worst set. Extra comparator copies with no positive payment can only
// increase the allowance. The endpoint also satisfies the stronger bound
// without a rounding tick.
function certificate(t) {
    let checks = 0;
    let tight = 0;
    const failures = [];
    const m = t.m;
    for (const p of t.positions) {
        for (let j = 1; j <= m; j++) {
            const { buy, deliver, rate } = coefficients(m, t.q, j);
            const K = Math.min(j, p.deliveries);
            let a = -deliver[0] * K;
            let b = -deliver[1] * K;
            const penalties = p.copies.map(h => {
                let da = 0;
                let db = 0;
                for (const e of h.history) {
                    const [x, y] = rate(e, p.side);
                    const [u, v] = rate(e, 1 - p.side);
                    a += x * e.dt;
                    b += y * e.dt;
                    da += (x + u) * e.dt;
                    db += (y + v) * e.dt;
                }
                return [da, db];
            }).sort(([x, y], [u, v]) => sign(m, u - x, v - y));
            for (let i = 0; i <= penalties.length; ++i) {
                const B = Math.min(i, j);
                const x = a + buy[0] * B;
                const y = b + buy[1] * B;
                const slack = sign(m, x, y);
                if (slack === 0) ++tight;
                if (slack < 0 || (j === m && sign(m, x - B, y) < 0)) {
                    failures.push([j, i, x, y]);
                }
                ++checks;
                if (i < penalties.length) {
                    a -= penalties[i][0];
                    b -= penalties[i][1];
                }
            }
        }
    }
    return { checks, tight, failures };
}

function script(m, q, sequence, clip = 7) {
    const t = new Reference(m, q, clip);
    const names = [new Map(), new Map()];
    const select = (side, label) => {
        const [key, index] = [label[0], Number(label.slice(1))];
        if (!names[side].has(key)) names[side].set(key, t.fresh(side));
        const p = names[side].get(key);
        verify(index <= p.copies.length, "missing occurrence");
        return p.copies[index] ?? t.expose(p);
    };
    const decisions = sequence.split(" ").map(word => {
        const [a, b] = word.split("/");
        return t.bid(select(0, a), select(1, b));
    });
    return { t, decisions, audit: certificate(t) };
}

function examples() {
    const before = script(2, Q, "p/p r/r s/s p1/z a/r1 a1/p1 a2/s1 a/z a1/z a2/z");
    verify(before.audit.failures.length === 0, "early saturation certificate");
    verify(before.t.firstAtSaturation === 1, "first delivery at saturation");
    verify(before.decisions.slice(-3).map(e => e.ticks).join() === "11244,0,0", "stale quote");

    const long = script(2, Q, "p/p q/q u/u v/v w/w a/p1 a/q1 p1/b q1/u1 q1/w1 u1/v1 u1/w1 u1/b a1/b1");
    const last = long.decisions.at(-1);
    verify(long.audit.failures.length === 0, "five-step certificate");
    verify(last.steps.join() === "7951,3293,23853,3293,10280", "short bid");
    verify(last.activations === 3 && last.deliveries === 2, "claim order");

    const sequence = "c/b b/c c1/b1 b1/b1 b1/a a/a1 a1/a a/c1 a1/c1";
    const protectedRun = script(2, 103, sequence);
    const raw = script(2, 103, sequence, 0);
    const prefix = script(2, 103, sequence.split(" ").slice(0, 7).join(" "));
    const parked = prefix.t.positions.at(-1);
    verify(parked.deliveries === 0 && prefix.t.quote(parked.copies[0]) === 0
        && protectedRun.decisions[7].ticks === 0, "unread parked heavy head");
    verify(protectedRun.audit.failures.length === 0, "clipped certificate");
    // A local proof failure without clipping. It is not a counterexample
    // to the overall competitive factor or necessarily a realizable graph.
    verify(raw.audit.failures.some(x => x.join() === "2,1,-99,70"), "negative control");

    const partial = script(2, 64, "p/p q/q r/r s/s p1/z q1/w a/p1 a/q1 r1/q1 b/q1 b/y b1/s1");
    const b = partial.t.positions.at(-2);
    verify(b.claim === 63 && partial.t.saturated(b) && !partial.audit.failures.length, "partial claim");
    const rounded = new Reference(10, Q);
    verify(rounded.extra({ claim: Q - 1 }) === rounded.limit, "rounded saturation");
    const different = script(4, Q, "b/b a/b1 a1/c a2/c1 a3/b2");
    verify(different.audit.failures.length === 0, "personal caps certificate");
    verify(different.decisions.at(-1).deliveries === 3, "cumulative behavior");
    return {
        saturation: before.decisions.slice(-3).map(e => e.ticks),
        fiveSteps: last.steps,
        unclipped: raw.audit.failures,
        unreadZeroQuote: parked.copies.map(h => [h.share, h.paid]),
        partialClaim: rounded.limit,
        tiedPersonalBid: different.decisions.at(-1).ticks,
    };
}

// The same bid stream is folded by saturated_tests.rs. An identifier is
// scoped to one role and history. Fold integer fields, never native padding.
function replay() {
    let state = 0x5a7881b3;
    const random = n => {
        state = (Math.imul(1664525, state) + 1013904223) >>> 0;
        return Math.floor(state * n / 4294967296);
    };
    let signature = 0xcbf29ce484222325n;
    const fold = words => {
        for (const word of words) {
            signature = BigInt.asUintN(64, (signature ^ BigInt(word)) * 1099511628211n);
        }
    };
    const totals = {
        histories: 0, bids: 0, steps: 0, deliveries: 0, firstAtSaturation: 0,
        largestFamily: 0, inequalities: 0, tight: 0,
    };
    for (const m of [2, 3, 4, 5, 7, 9, 10, 13, 16, 31]) {
        for (const q of [64, 65, 94, 103, 256, Q]) {
            for (let k = 0; k < 8; k++) {
                const t = new Reference(m, q);
                const pool = [[], []];
                const pick = side => {
                    const key = random(8);
                    const p = pool[side][key] ??= t.fresh(side);
                    const open = p.copies.filter(h => !h.done);
                    const head = open.length === 0 || random(8) < 5
                        ? t.expose(p) : open[random(open.length)];
                    return [key, head];
                };
                const bids = 17 + (97 * k) % 151;
                fold([m, q, bids]);
                for (let i = 0; i < bids; ++i) {
                    const [a, x] = pick(0);
                    const [b, y] = pick(1);
                    const e = t.bid(x, y);
                    fold([
                        a, x.number, b, y.number,
                        e.ticks, e.steps.length, e.reserves, e.activations, e.deliveries,
                        t.quote(x), t.quote(y),
                    ]);
                }
                fold(t.counters());
                const audit = certificate(t);
                verify(audit.failures.length === 0, "certificate");
                totals.histories++;
                totals.bids += bids;
                totals.steps += t.steps;
                totals.deliveries += t.deliveries;
                totals.firstAtSaturation += t.firstAtSaturation;
                totals.largestFamily = Math.max(totals.largestFamily, ...t.positions.map(p => p.copies.length));
                totals.inequalities += audit.checks;
                totals.tight += audit.tight;
            }
        }
    }
    return { ...totals, signature: signature.toString(16).padStart(16, "0") };
}

export { Q, Reference, certificate, examples, replay, sign, verify };
