use super::*;
use Role::{Forward, Reverse};

struct Rig {
    clock: Clock,
    slots: Vec<Position>,
}

impl Rig {
    fn new(n: u32, q: u32) -> Self {
        Self {
            clock: Clock::new(n, q).unwrap(),
            slots: Vec::new(),
        }
    }

    fn fresh(&mut self, role: Role) -> Head {
        let id = self.clock.stats().positions;
        self.slots.push(Position::default());
        self.clock.expose(&mut self.slots, id, role).unwrap()
    }

    fn again(&mut self, prior: &Head) -> Head {
        let role = self.slots[prior.id() as usize].0.role;
        self.clock
            .expose(&mut self.slots, prior.id(), role)
            .unwrap()
    }

    fn go(&mut self, left: &mut Head, right: &mut Head) -> Event {
        let e = self.clock.advance(&mut self.slots, left, right).unwrap();
        assert!((1..=5).contains(&e.steps));
        assert!(e.ticks <= self.clock.grid.ticks);
        assert_eq!(e.deliveries & 1 != 0, left.done());
        assert_eq!(e.deliveries & 2 != 0, right.done());
        e
    }

    fn quote(&self, h: &Head) -> u32 {
        self.clock.quote(&self.slots, h).unwrap()
    }

    fn slot(&self, h: &Head) -> Cell {
        self.slots[h.id() as usize].0
    }
}

#[test]
fn quotient_including_exact_squares_and_endpoint_products() {
    let top = u32::MAX;
    for n in [2, 3, 4, 9, 64, 127, 511, 65535u32.pow(2), top - 1, top] {
        for q in [64, 100, 1 << 30, top] {
            let p = Grid::new(n, q).unwrap();
            let n = u64::from(n);
            let q = u64::from(q);
            for z in [0, 1, n, q, n * q - 1, n * q] {
                let expected = if z == 0 {
                    0
                } else {
                    1 + ((u128::from(z).pow(2) - 1) / u128::from(n)).isqrt()
                };
                assert_eq!(u128::from(p.up(z).unwrap()), expected);
            }
            assert_eq!(p.up(n * q + 1), Err(Error::Bounds));
        }
    }
    assert!(matches!(Clock::new(1, 64), Err(Error::Configuration)));
    assert!(matches!(Clock::new(2, 63), Err(Error::Configuration)));
    let mut t = Rig::new(top, top);
    let mut x = t.fresh(Forward);
    let mut y = t.fresh(Reverse);
    assert_eq!(t.go(&mut x, &mut y).ticks, top);
    let mut u = t.again(&x);
    let mut v = t.again(&y);
    assert_eq!(t.go(&mut u, &mut v).ticks, 1 << 16);
}

#[test]
fn tied_claims_and_zero_service_arrival() {
    let mut t = Rig::new(4, 64);
    let mut x = t.fresh(Forward);
    let mut y = t.fresh(Reverse);
    assert_eq!(t.go(&mut x, &mut y).deliveries, BOTH);
    let mut a = t.again(&x);
    let mut b = t.again(&y);
    assert_eq!(t.go(&mut a, &mut b).ticks, 32);
    let mut a = t.again(&x);
    let mut b = t.again(&y);
    let e = t.go(&mut a, &mut b);
    assert_eq!((e.ticks, e.activations, e.deliveries), (32, BOTH, BOTH));
    assert!(t.slot(&x).won);
    assert_eq!((t.slot(&x).credit, t.slot(&y).credit), (64, 0));
    let mut a = t.again(&x);
    let mut b = t.again(&y);
    let e = t.go(&mut a, &mut b);
    assert_eq!((e.ticks, e.deliveries, t.quote(&b)), (0, FORWARD, 32));
    assert_eq!((a.0.share, a.0.private, b.0.private), (0, 0, 0));
    let s = t.clock.stats();
    assert_eq!(
        (s.positions, s.exposures, s.deliveries, s.drains),
        (2, 8, 7, 2)
    );
    assert_eq!(
        (
            s.steps,
            s.activations,
            s.zero_steps,
            s.zero_service_deliveries
        ),
        (4, 2, 1, 1)
    );
    assert_eq!(
        (
            s.overlaps,
            s.overlap_ticks,
            s.claimed_ticks,
            s.virtual_ticks
        ),
        (1, 64, 64, 128)
    );
    assert!(matches!(
        t.clock.expose(&mut t.slots, 0, Forward),
        Err(Error::CopyLimit)
    ));
    assert_eq!(t.clock.quote(&t.slots, &a), Err(Error::Delivered));
}

#[test]
fn requote_the_parked_head_after_another_delivery() {
    let mut t = Rig::new(3, 94);
    let mut a = t.fresh(Forward);
    let mut b = t.fresh(Reverse);
    t.go(&mut a, &mut b);
    let mut parked = t.fresh(Forward);
    let mut b1 = t.again(&b);
    t.go(&mut parked, &mut b1);
    let mut other = t.again(&parked);
    let mut target = t.fresh(Reverse);
    t.go(&mut other, &mut target);
    let mut b2 = t.again(&b);
    t.go(&mut parked, &mut b2);
    let mut last = t.again(&parked);
    let mut right = t.again(&target);
    assert_eq!(t.quote(&parked), 9);
    let e = t.clock.step(&mut t.slots, &mut last, &mut right).unwrap();
    assert_eq!(
        (e.ticks, e.activations, e.deliveries, t.quote(&parked)),
        (23, FORWARD, 0, 0)
    );
    assert_eq!(t.go(&mut last, &mut right).deliveries, FORWARD);
    assert_eq!(
        (parked.done(), parked.0.private, t.quote(&parked)),
        (false, 14, 9)
    );
}

#[test]
fn the_exact_grid_allocation_is_cumulative() {
    for q in [64, 1 << 16, 1 << 30] {
        let mut t = Rig::new(4, q);
        let mut a = t.fresh(Forward);
        let mut b = t.fresh(Reverse);
        t.go(&mut a, &mut b);
        let mut first = t.fresh(Forward);
        let mut b1 = t.again(&b);
        t.go(&mut first, &mut b1);
        let mut second = t.again(&first);
        let mut c = t.fresh(Reverse);
        t.go(&mut second, &mut c);
        let mut third = t.again(&first);
        let mut c1 = t.again(&c);
        t.go(&mut third, &mut c1);
        let mut fourth = t.again(&first);
        let mut b2 = t.again(&b);
        let z = t.go(&mut fourth, &mut b2);
        assert_eq!(
            (z.ticks, z.activations, z.deliveries),
            (q / 4, FORWARD, FORWARD)
        );
        assert_eq!(t.slot(&fourth).credit, q / 2);
        assert_eq!((t.quote(&first), t.quote(&b2)), (q / 4, q / 4));
    }
}

#[test]
fn heavy_share_clip_preserves_the_delivery_certificate() {
    // Two copies, Q=103. First and second copies use lower/upper case.
    // cb bc CB BB Ba aA Aa aC AC
    let mut t = Rig::new(2, 103);
    let mut c = t.fresh(Forward);
    let mut br = t.fresh(Reverse);
    t.go(&mut c, &mut br);
    let mut b = t.fresh(Forward);
    let mut cr = t.fresh(Reverse);
    t.go(&mut b, &mut cr);
    let mut c1 = t.again(&c);
    let mut br1 = t.again(&br);
    t.go(&mut c1, &mut br1);
    let mut b1 = t.again(&b);
    t.go(&mut b1, &mut br1);
    let mut ar = t.fresh(Reverse);
    t.go(&mut b1, &mut ar);
    let mut a = t.fresh(Forward);
    let mut ar1 = t.again(&ar);
    t.go(&mut a, &mut ar1);
    let mut a1 = t.again(&a);
    t.go(&mut a1, &mut ar);
    let mut cr1 = t.again(&cr);
    assert_eq!(t.go(&mut a, &mut cr1).ticks, 0);
    t.go(&mut a1, &mut cr1);
    assert_eq!((a.0.share, a1.0.share), (100, 3));
    assert_eq!((a.0.private, a1.0.private), (0, 73));
    assert_eq!(t.clock.stats().clipped_splits, 1);
    let coefficient = 103 + a1.0.private - a.0.private - a.0.share;
    // Without clipping the coefficient is 70 and scaled slack is negative.
    assert!(2 * coefficient.pow(2) > 99 * 99);
}

#[test]
fn stale_or_invalid_inputs_do_not_commit_a_partial_step() {
    let mut t = Rig::new(2, 64);
    let mut l = t.fresh(Forward);
    let mut r = t.fresh(Reverse);
    let mut other = Rig::new(2, 64);
    let foreign = other.fresh(Forward);
    assert_eq!(t.clock.quote(&t.slots, &foreign), Err(Error::Stale));
    assert!(matches!(
        t.clock.expose(&mut t.slots, 1, Forward),
        Err(Error::Role)
    ));
    assert!(matches!(
        t.clock.expose(&mut t.slots, NONE, Forward),
        Err(Error::Bounds)
    ));
    assert_eq!(t.clock.step(&mut t.slots, &mut r, &mut l), Err(Error::Role));
    t.clock.counts.steps = u64::MAX;
    let before = t.clock.stats();
    assert_eq!(
        t.clock.step(&mut t.slots, &mut l, &mut r),
        Err(Error::Overflow)
    );
    assert_eq!(t.clock.stats(), before);
    assert_eq!((l.0.share, r.0.share, t.quote(&l)), (0, 0, 64));
    t.clock.counts.steps = 0;
    t.go(&mut l, &mut r);

    // The child wants to claim against an unrelated parked parent. Its missing
    // parent must abort before any new private payments reach the live bank.
    let mut a = t.again(&l);
    let mut b = t.fresh(Reverse);
    let saved = std::mem::take(&mut t.slots[1]);
    let before = t.clock.stats();
    assert_eq!(
        t.clock.step(&mut t.slots, &mut a, &mut b),
        Err(Error::Stale)
    );
    assert_eq!(t.clock.stats(), before);
    assert_eq!((a.0.private, b.0.share), (0, 0));
    t.slots[1] = saved;
    assert_eq!(t.go(&mut a, &mut b).ticks, 27);
    assert_eq!((t.slot(&l).credit, t.slot(&r).credit), (64, 0));
    assert!(t.slot(&l).won);
}

#[test]
fn bounded_slot_layout() {
    use std::mem::size_of;
    assert_eq!(size_of::<Position>(), 56);
    assert_eq!(size_of::<Head>(), 24);
    assert!(size_of::<Clock>() <= 192);
}

// Exact same 224 deterministic synthetic histories as the independent JS and
// Python replay. Fold only integer event fields, never native struct padding.
struct Schedule(u32);

impl Schedule {
    fn random(&mut self, n: usize) -> usize {
        self.0 = self.0.wrapping_mul(1664525).wrapping_add(1013904223);
        ((u64::from(self.0) * n as u64) >> 32) as usize
    }

    fn pick(
        &mut self,
        t: &mut Rig,
        side: Role,
        pool: &mut [Vec<Head>; 4],
    ) -> Option<(usize, usize)> {
        let n = t.clock.grid.cap as usize;
        let mut keys = [0; 4];
        let mut choices = 0;
        for (i, row) in pool.iter().enumerate() {
            if row.len() < n || row.iter().any(|h| !h.done()) {
                keys[choices] = i;
                choices += 1;
            }
        }
        if choices == 0 {
            return None;
        }
        let key = keys[self.random(choices)];
        let row = &mut pool[key];
        let mut open = [0; 8];
        let mut count = 0;
        for (i, h) in row.iter().enumerate() {
            if !h.done() {
                open[count] = i;
                count += 1;
            }
        }
        if row.len() < n && (count == 0 || self.random(2) == 0) {
            let h = match row.first() {
                Some(h) => t.again(h),
                None => t.fresh(side),
            };
            row.push(h);
            Some((key, row.len() - 1))
        } else {
            Some((key, open[self.random(count)]))
        }
    }
}

fn fold(value: &mut u64, words: &[u64]) {
    for &word in words {
        *value = (*value ^ word).wrapping_mul(1_099_511_628_211);
    }
}

fn fold_side(value: &mut u64, t: &Rig, key: (usize, usize), head: &Head) {
    let c = t.slot(head);
    let (reserve, mass) = if c.phase == Phase::Reserve {
        (c.supply, 0)
    } else {
        (0, c.supply)
    };
    let active = c.phase == Phase::Active;
    let claim = if active { c.credit } else { 0 };
    let incoming = if c.won {
        c.credit - c.outgoing
    } else {
        c.credit
    };
    fold(
        value,
        &[
            key.0 as u64,
            key.1 as u64,
            reserve,
            u64::from(head.0.share),
            u64::from(head.0.private),
            c.closed,
            c.paid,
            mass,
            u64::from(incoming),
            u64::from(c.outgoing),
            u64::from(active),
            u64::from(claim),
            u64::from(head.done()),
            u64::from(c.won),
        ],
    );
}

#[test]
fn deterministic_cross_language_controls() {
    let mut generator = Schedule(0xf709_0783);
    let mut signature = 0xcbf2_9ce4_8422_2325;
    let mut events = 0;
    for n in 2..=8 {
        for j in 0..32 {
            let q = 64 + 17 * j;
            let mut t = Rig::new(n, q);
            let mut f = std::array::from_fn(|_| Vec::new());
            let mut r = std::array::from_fn(|_| Vec::new());
            for _ in 0..1 + j * 137 % (n * 7) {
                let left = generator.pick(&mut t, Forward, &mut f);
                let right = generator.pick(&mut t, Reverse, &mut r);
                let (Some(x), Some(y)) = (left, right) else {
                    break;
                };
                let a = &mut f[x.0][x.1];
                let b = &mut r[y.0][y.1];
                let mut steps = 0;
                loop {
                    steps += 1;
                    assert!(steps <= 5);
                    let e = t.clock.step(&mut t.slots, a, b).unwrap();
                    fold(
                        &mut signature,
                        &[u64::from(n), u64::from(q), u64::from(e.ticks)],
                    );
                    fold_side(&mut signature, &t, x, a);
                    fold_side(&mut signature, &t, y, b);
                    events += 1;
                    if e.deliveries != 0 {
                        break;
                    }
                }
            }
            let s = t.clock.stats();
            assert!(s.claimed_ticks <= s.overlap_ticks);
            assert!(s.steps <= s.deliveries + s.drains + s.activations);
            assert!(s.overlaps <= s.drains);
            assert!(s.deliveries <= s.exposures);
        }
    }
    assert_eq!(events, 4474);
    assert_eq!(signature, 0x1d65_0711_8459_258d);
}
#[test]
fn parked_heads_can_require_all_five_events() {
    // A pure kernel trace. Tie five seed pairs; use their *second*
    // occurrences below to build two partially drained reserves.
    let mut t = Rig::new(2, 64);
    let mut seed = || {
        let mut x = t.fresh(Forward);
        let mut y = t.fresh(Reverse);
        assert_eq!(t.go(&mut x, &mut y).deliveries, BOTH);
        (t.again(&x), t.again(&y))
    };
    let (mut p, mut pr) = seed();
    let (mut q, mut qr) = seed();
    let (mut u, mut ur) = seed();
    let (_, mut vr) = seed();
    let (_, mut wr) = seed();
    let mut a = t.fresh(Forward);
    let mut b = t.fresh(Reverse);
    assert_eq!(t.go(&mut a, &mut pr).ticks, 27);
    assert_eq!(t.go(&mut a, &mut qr).ticks, 27);
    assert_eq!(t.go(&mut p, &mut b).ticks, 46);
    assert_eq!(t.go(&mut q, &mut ur).ticks, 27);
    assert_eq!(t.go(&mut q, &mut wr).ticks, 19);
    assert_eq!(t.go(&mut u, &mut vr).ticks, 27);
    assert_eq!(t.go(&mut u, &mut wr).ticks, 8);
    assert_eq!(t.go(&mut u, &mut b).ticks, 11);
    assert_eq!((t.quote(&a), t.quote(&b)), (10, 7));

    // Two drains, two activations and one delivery, in 7+3+24+3+9 ticks.
    let mut left = t.again(&a);
    let mut right = t.again(&b);
    let e = t.go(&mut left, &mut right);
    assert_eq!(
        (e.steps, e.ticks, e.activations, e.deliveries),
        (5, 46, BOTH, REVERSE)
    );
    assert_eq!(t.quote(&left), 3);
}
