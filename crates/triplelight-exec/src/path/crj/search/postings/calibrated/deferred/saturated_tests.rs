use super::super::Kernel;
use super::super::basis::{FORWARD, REVERSE};
use super::*;
use Role::{Forward, Reverse};

const Q: u32 = 65_536;

struct Rig {
    clock: Clock,
    bank: Vec<Position>,
    ticks: u32,
    width: u32,
}

impl Rig {
    fn new(width: u32, ticks: u32) -> Self {
        Self {
            clock: Clock::new(width, ticks).unwrap(),
            bank: Vec::new(),
            ticks,
            width,
        }
    }

    fn fresh(&mut self, role: Role) -> Head {
        let id = self.clock.stats().positions;
        self.bank.push(Position::default());
        self.clock.expose(&mut self.bank, id, role).unwrap()
    }

    fn again(&mut self, h: &Head) -> Head {
        let role = self.cell(h).role;
        self.clock.expose(&mut self.bank, h.id(), role).unwrap()
    }

    fn go(&mut self, x: &mut Head, y: &mut Head) -> Event {
        let event = self.clock.advance(&mut self.bank, x, y).unwrap();
        let max = if self.width == 2 { 5 } else { 3 };
        assert!((1..=max).contains(&event.steps));
        assert!(event.ticks <= self.ticks);
        assert_eq!(event.deliveries & FORWARD != 0, x.done());
        assert_eq!(event.deliveries & REVERSE != 0, y.done());
        event
    }

    fn pair(&mut self) -> (Head, Head) {
        let mut x = self.fresh(Forward);
        let mut y = self.fresh(Reverse);
        let e = self.go(&mut x, &mut y);
        assert_eq!((e.ticks, e.deliveries), (self.ticks, BOTH));
        (self.again(&x), self.again(&y))
    }

    fn cell(&self, h: &Head) -> Cell {
        self.bank[h.id() as usize].0
    }

    fn quote(&self, h: &Head) -> u32 {
        self.clock.quote(&self.bank, h).unwrap()
    }

    fn snapshot(&self, x: &Head, y: &Head) -> (Stats, Vec<Cell>, [CopyState; 2]) {
        (
            self.clock.stats(),
            self.bank.iter().map(|p| p.0).collect(),
            [x.0, y.0],
        )
    }
}

#[test]
fn compact_slots_keep_the_scope_niche() {
    assert_eq!(size_of::<Position>(), 32);
    assert_eq!(size_of::<Head>(), 16);
    assert_eq!(size_of::<Option<Head>>(), 16);
    assert!(size_of::<Option<(u32, Head)>>() <= 24);
    assert!(size_of::<Clock>() <= 192);
}

#[test]
fn compact_balances_cover_every_boundary() {
    let top = u32::MAX;
    for m in [2, 3, 4, 5, 10, 127, 65535u32.pow(2), top - 1, top] {
        for q in [64, 103, Q - 1, Q] {
            let p = Grid::new(m, q).unwrap();
            assert_eq!(p.extension(q + 1), Err(Error::Invariant));
            assert_eq!(p.extension(0), Ok(p.unclaimed));
            assert_eq!(p.extension(q), Ok(0));
            let mut previous = u32::MAX;
            for f in 0..=q {
                let remaining = p.extension(f).unwrap();
                assert!(remaining <= previous && remaining <= q - f);
                previous = remaining;
            }
        }
    }
    for (m, q) in [(1, Q), (2, 63), (2, Q + 1)] {
        assert!(matches!(Clock::new(m, q), Err(Error::Configuration)));
    }
    let mut t = Rig::new(top, Q);
    assert_eq!(t.clock.grid.activation, u32::MAX - Q + 1);
    let price = &t.clock.grid;
    assert_eq!(price.full, 2);
    assert_eq!(price.unclaimed, Q - 1);
    assert_eq!(Basis::new(top, Q).unwrap().ceiling(0), Ok(u64::from(top)));
    let (mut x, mut y) = t.pair();
    assert_eq!(t.go(&mut x, &mut y).ticks, 2);
    // A full claim suffices for immediate saturation. It is not necessary.
    let grid = Grid::new(10, Q).unwrap();
    assert_eq!(grid.activation, 141708);
    assert_eq!(grid.extension(Q - 1), Ok(0));
    assert_eq!(grid.extension(Q - 2), Ok(1));
}

#[test]
fn role_order_wins_the_claim_and_the_width_never_limits_exposure() {
    let mut t = Rig::new(4, Q);
    let (mut x, mut y) = t.pair();
    assert_eq!(t.go(&mut x, &mut y).ticks, Q / 2);
    let mut x = t.again(&x);
    let mut y = t.again(&y);
    let event = t.go(&mut x, &mut y);
    assert_eq!(
        (event.ticks, event.activations, event.deliveries),
        (Q / 2, BOTH, BOTH)
    );
    assert_eq!(
        (t.cell(&x).overlap.amount(), t.cell(&y).overlap.amount()),
        (Q, 0)
    );
    assert!(t.cell(&x).saturated());
    assert!(!t.cell(&y).saturated());

    let mut a = t.again(&x);
    let mut b = t.again(&y);
    let free = t.go(&mut a, &mut b);
    assert_eq!(
        (free.ticks, free.deliveries, t.quote(&b)),
        (0, FORWARD, Q / 2)
    );
    let mut extra = t.fresh(Forward);
    assert_eq!(t.go(&mut extra, &mut b).deliveries, REVERSE);
    assert!(t.cell(&b).saturated());
    for _ in 0..4096 {
        let mut left = t.again(&x);
        let mut right = t.again(&y);
        let e = t.go(&mut left, &mut right);
        assert_eq!((e.ticks, e.steps, e.deliveries), (0, 1, BOTH));
    }
    let s = t.clock.stats();
    assert_eq!((s.positions, s.exposures, s.deliveries), (3, 8201, 8200));
    assert_eq!((s.activations, s.saturations, s.saturated_first), (2, 2, 0));
    assert_eq!((s.zero_steps, s.zero_service_deliveries), (4097, 8193));
    assert_eq!(
        (s.claimed_ticks, s.overlap_ticks),
        (u64::from(Q), u64::from(Q))
    );
    assert_eq!(t.clock.quote(&t.bank, &x), Err(Error::Delivered));
}

#[test]
fn global_saturation_can_trigger_the_very_first_purchase() {
    // Lowercase denotes the first copy. Next copies are uppercase and a2.
    // pp rr ss Pz aR AP a2S az Az a2z.
    let mut t = Rig::new(2, Q);
    let (mut p, mut rp) = t.pair();
    let (_, mut r) = t.pair();
    let (_, mut s) = t.pair();
    let mut z = t.fresh(Reverse);
    assert_eq!(t.go(&mut p, &mut z).ticks, 27146);
    let mut a = t.fresh(Forward);
    assert_eq!(t.go(&mut a, &mut r).ticks, 27146);
    let mut a1 = t.again(&a);
    assert_eq!(t.go(&mut a1, &mut rp).ticks, 46341);
    let mut a2 = t.again(&a);
    assert_eq!(t.go(&mut a2, &mut s).ticks, 27146);
    let position = t.cell(&a);
    assert_eq!(position.remaining, 11244);
    assert_eq!(position.phase, Phase::Active);
    assert!(!position.delivered);
    assert_eq!(t.clock.stats().saturated_first, 0);
    let last = t.go(&mut a, &mut z);
    assert_eq!((last.ticks, last.deliveries), (11244, FORWARD));
    assert!(t.cell(&a).saturated());
    assert_eq!(t.clock.stats().saturated_first, 1);
    for parked in [&mut a1, &mut a2] {
        assert_eq!(t.quote(parked), 0);
        assert_eq!(t.go(parked, &mut z).ticks, 0);
    }
    // Two zero-tick deliveries came from previously charged parked heads.
    let s = t.clock.stats();
    assert_eq!((s.zero_steps, s.zero_service_deliveries), (2, 0));
}

fn five_steps(q: u32) -> (Rig, Head, Head) {
    // pp qq uu vv ww aP aQ Pb QU QW UV UW Ub AB.
    let mut t = Rig::new(2, q);
    let (mut p, mut rp) = t.pair();
    let (mut q, mut rq) = t.pair();
    let (mut u, mut ru) = t.pair();
    let (_, mut rv) = t.pair();
    let (_, mut rw) = t.pair();
    let mut a = t.fresh(Forward);
    let mut b = t.fresh(Reverse);
    t.go(&mut a, &mut rp);
    t.go(&mut a, &mut rq);
    t.go(&mut p, &mut b);
    t.go(&mut q, &mut ru);
    t.go(&mut q, &mut rw);
    t.go(&mut u, &mut rv);
    t.go(&mut u, &mut rw);
    t.go(&mut u, &mut b);
    let left = t.again(&a);
    let right = t.again(&b);
    (t, left, right)
}

#[test]
fn both_drains_and_both_activations_can_precede_delivery() {
    for (q, increments, pending) in [
        (64, [7, 3, 24, 3, 11], 1),
        (Q, [7951, 3293, 23853, 3293, 10280], 965),
    ] {
        let (mut t, mut x, mut y) = five_steps(q);
        for (i, dt) in increments.into_iter().enumerate() {
            let e = t.clock.step(&mut t.bank, &mut x, &mut y).unwrap();
            assert_eq!(e.ticks, dt);
            assert_eq!(e.deliveries, if i == 4 { REVERSE } else { 0 });
        }
        assert_eq!(t.quote(&x), pending);
        let (mut all, mut x, mut y) = five_steps(q);
        let e = all.go(&mut x, &mut y);
        assert_eq!(e.ticks, increments.iter().sum::<u32>());
        assert_eq!((e.steps, e.activations, e.deliveries), (5, BOTH, REVERSE));
        assert_eq!(all.quote(&x), pending);
        assert_eq!(all.clock.stats(), t.clock.stats());
    }
}

#[test]
fn even_a_fault_on_the_fifth_event_rolls_back_the_whole_bid() {
    let (mut t, mut x, mut y) = five_steps(Q);
    let steps = t.clock.stats().steps;
    t.clock.counts.steps = u64::MAX - 4;
    let before = t.snapshot(&x, &y);
    assert_eq!(
        t.clock.advance(&mut t.bank, &mut x, &mut y),
        Err(Error::Overflow)
    );
    assert_eq!(before, t.snapshot(&x, &y));
    t.clock.counts.steps = steps;
    assert_eq!(t.go(&mut x, &mut y).steps, 5);
}

#[test]
fn stale_banks_and_failed_external_claims_do_not_publish_debits() {
    let mut t = Rig::new(2, Q);
    let (mut x, parent) = t.pair();
    let mut other = Rig::new(2, Q);
    let foreign = other.fresh(Forward);
    assert_eq!(t.clock.quote(&t.bank, &foreign), Err(Error::Stale));
    assert!(matches!(
        t.clock.expose(&mut t.bank, x.id(), Reverse),
        Err(Error::Role)
    ));
    assert!(matches!(
        t.clock.expose(&mut t.bank, NONE, Forward),
        Err(Error::Bounds)
    ));
    let mut y = t.fresh(Reverse);
    let before = t.snapshot(&x, &y);
    assert_eq!(
        t.clock.advance(&mut t.bank, &mut y, &mut x),
        Err(Error::Role)
    );
    assert_eq!(before, t.snapshot(&x, &y));

    let slot = parent.id() as usize;
    let saved = std::mem::take(&mut t.bank[slot]);
    let missing = t.snapshot(&x, &y);
    assert_eq!(
        t.clock.advance(&mut t.bank, &mut x, &mut y),
        Err(Error::Stale)
    );
    assert_eq!(missing, t.snapshot(&x, &y));
    t.bank[slot] = saved;

    let deliveries = t.clock.stats().deliveries;
    t.clock.counts.deliveries = u64::MAX;
    let fault = t.snapshot(&x, &y);
    assert_eq!(
        t.clock.advance(&mut t.bank, &mut x, &mut y),
        Err(Error::Overflow)
    );
    assert_eq!(fault, t.snapshot(&x, &y));
    t.clock.counts.deliveries = deliveries;
    assert_eq!(t.cell(&parent).overlap.amount(), Q);
    assert_eq!(t.go(&mut x, &mut y).ticks, 27146);
    assert_eq!(
        (
            t.cell(&x).overlap.amount(),
            t.cell(&parent).overlap.amount()
        ),
        (Q, 0)
    );

    t.clock.counts.exposures = u64::MAX;
    let id = t.clock.stats().positions;
    t.bank.push(Position::default());
    let frozen = t.snapshot(&x, &y);
    assert!(matches!(
        t.clock.expose(&mut t.bank, id, Forward),
        Err(Error::Overflow)
    ));
    assert_eq!(frozen, t.snapshot(&x, &y));
}

#[test]
fn adjusted_mass_protects_a_parked_heavy_copy() {
    // cb bc CB BB Ba aA Aa aC AC. Removing the clip makes the local
    // delivery certificate negative by 99 - 70 sqrt(2) ticks.
    let mut t = Rig::new(2, 103);
    let (mut c1, mut br1) = t.pair();
    let (mut b1, mut cr1) = t.pair();
    t.go(&mut c1, &mut br1);
    t.go(&mut b1, &mut br1);
    let mut ar = t.fresh(Reverse);
    t.go(&mut b1, &mut ar);
    let mut a = t.fresh(Forward);
    let mut ar1 = t.again(&ar);
    t.go(&mut a, &mut ar1);
    let mut a1 = t.again(&a);
    t.go(&mut a1, &mut ar);
    assert_eq!(a.0.local, 100);
    assert!(!t.cell(&a).delivered);
    assert!(!t.cell(&a).saturated());
    assert_eq!(t.quote(&a), 0);
    assert_eq!(t.go(&mut a, &mut cr1).ticks, 0);
    assert_eq!(t.go(&mut a1, &mut cr1).ticks, 39);
    assert_eq!(t.clock.stats().clipped_splits, 1);
}

#[test]
fn independent_personal_caps_differ_from_cumulative_quotes_on_an_exact_grid() {
    // bb aB Ac a2C a3b2. Earlier cumulative service at the same resolution
    // delivered only the forward head after one quarter unit on the last bid.
    let mut t = Rig::new(4, Q);
    let (_, mut b1) = t.pair();
    let mut a = t.fresh(Forward);
    t.go(&mut a, &mut b1);
    let mut a1 = t.again(&a);
    let mut c = t.fresh(Reverse);
    t.go(&mut a1, &mut c);
    let mut a2 = t.again(&a);
    let mut c1 = t.again(&c);
    t.go(&mut a2, &mut c1);
    let mut a3 = t.again(&a);
    let mut b2 = t.again(&b1);
    let e = t.go(&mut a3, &mut b2);
    assert_eq!((e.ticks, e.steps, e.deliveries), (Q / 2, 2, BOTH));
    assert_eq!(t.cell(&a).overlap.amount(), Q / 2);
    assert_eq!(t.quote(&a), 0);
}

#[test]
fn a_partial_overlap_can_exhaust_the_budget_at_activation() {
    // pp qq rr ss Pz Qw aP aQ RQ bQ by BS.
    let mut t = Rig::new(2, 64);
    let (mut p, mut rp) = t.pair();
    let (mut q, mut rq) = t.pair();
    let (mut r, _) = t.pair();
    let (_, mut s) = t.pair();
    let mut z = t.fresh(Reverse);
    let mut w = t.fresh(Reverse);
    t.go(&mut p, &mut z);
    t.go(&mut q, &mut w);
    let mut a = t.fresh(Forward);
    t.go(&mut a, &mut rp);
    t.go(&mut a, &mut rq);
    t.go(&mut r, &mut rq);
    assert_eq!(t.quote(&rq), 1);
    let mut b = t.fresh(Forward);
    t.go(&mut b, &mut rq);
    let mut y = t.fresh(Reverse);
    assert_eq!(t.go(&mut b, &mut y).ticks, 63);
    let mut b1 = t.again(&b);
    let e = t.go(&mut b1, &mut s);
    assert_eq!((e.ticks, e.activations, e.deliveries), (27, BOTH, BOTH));
    assert_eq!(t.cell(&b).overlap.amount(), 63);
    assert_eq!(t.cell(&y).overlap.amount(), 0);
    assert!(t.cell(&b).saturated());
}

// saturation_reference.mjs stores full histories and pays individual heads directly. Fold
// the same stream of bid fields and counters, independent of native layout.
struct Draw(u32);

impl Draw {
    fn index(&mut self, n: usize) -> usize {
        self.0 = self.0.wrapping_mul(1664525).wrapping_add(1013904223);
        ((u64::from(self.0) * n as u64) >> 32) as usize
    }

    fn pick<'a>(
        &mut self,
        t: &mut Rig,
        role: Role,
        rows: &'a mut [Vec<Head>; 8],
    ) -> (usize, usize, &'a mut Head) {
        let key = self.index(rows.len());
        let row = &mut rows[key];
        let open = row.iter().filter(|h| !h.done()).count();
        let id = if open == 0 || self.index(8) < 5 {
            let new = match row.first() {
                Some(first) => t.again(first),
                None => t.fresh(role),
            };
            row.push(new);
            row.len() - 1
        } else {
            let i = self.index(open);
            row.iter()
                .enumerate()
                .filter(|(_, h)| !h.done())
                .nth(i)
                .unwrap()
                .0
        };
        (key, id, &mut row[id])
    }
}

fn fold(value: &mut u64, words: &[u64]) {
    for &word in words {
        *value = (*value ^ word).wrapping_mul(1_099_511_628_211);
    }
}

fn counters(s: Stats) -> [u64; 16] {
    assert!(s.saturated_first <= s.saturations);
    assert!(s.saturations <= s.activations && s.activations <= s.drains);
    assert!(s.drains <= u64::from(s.positions));
    let replays = s.saturated_deliveries.checked_sub(s.saturations).unwrap();
    assert!(s.zero_service_deliveries <= replays);
    assert!(s.zero_service_deliveries <= 2 * s.zero_steps);
    assert!(s.zero_steps <= replays + s.clipped_splits);
    [
        u64::from(s.positions),
        s.exposures,
        s.deliveries,
        s.steps,
        s.drains,
        s.activations,
        s.saturations,
        s.saturated_first,
        s.saturated_deliveries,
        s.clipped_splits,
        s.overlaps,
        s.overlap_ticks,
        s.claimed_ticks,
        s.zero_steps,
        s.zero_service_deliveries,
        u64::try_from(s.virtual_ticks).unwrap(),
    ]
}

#[test]
fn full_history_reference_agrees_on_every_bid_and_complete_counter_stream() {
    let mut rng = Draw(0x5a78_81b3);
    let mut signature = 0xcbf2_9ce4_8422_2325;
    let mut totals = [0u64; 4];
    for m in [2, 3, 4, 5, 7, 9, 10, 13, 16, 31] {
        for q in [64, 65, 94, 103, 256, Q] {
            for k in 0..8 {
                let mut t = Rig::new(m, q);
                let mut left = std::array::from_fn(|_| Vec::new());
                let mut right = std::array::from_fn(|_| Vec::new());
                let bids = 17 + (97 * k) % 151;
                fold(&mut signature, &[u64::from(m), u64::from(q), bids]);
                for _ in 0..bids {
                    let (a, i, x) = rng.pick(&mut t, Forward, &mut left);
                    let (b, j, y) = rng.pick(&mut t, Reverse, &mut right);
                    let event = t.go(x, y);
                    let debt = |h: &Head| if h.done() { DONE } else { t.quote(h) };
                    fold(
                        &mut signature,
                        &[
                            a as u64,
                            i as u64,
                            b as u64,
                            j as u64,
                            u64::from(event.ticks),
                            u64::from(event.steps),
                            u64::from(event.reserves),
                            u64::from(event.activations),
                            u64::from(event.deliveries),
                            u64::from(debt(x)),
                            u64::from(debt(y)),
                        ],
                    );
                }
                let s = t.clock.stats();
                fold(&mut signature, &counters(s));
                totals[0] += bids;
                totals[1] += s.steps;
                totals[2] += s.deliveries;
                totals[3] += s.saturated_first;
                assert!(s.deliveries <= s.exposures);
                assert!(s.steps <= s.deliveries + s.drains + s.activations);
                assert!(s.saturations <= s.activations && s.activations <= s.drains);
                assert!(s.claimed_ticks <= s.overlap_ticks);
            }
        }
    }
    assert_eq!(totals, [44280, 48272, 63456, 78]);
    assert_eq!(signature, 0x0a2e_0adf_272e_836d);
}
