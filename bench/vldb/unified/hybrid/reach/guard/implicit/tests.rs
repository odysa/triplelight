use super::super::{Guard, Lookup, Window};
use super::*;

fn axis(keys: &[Option<u64>]) -> Factor {
    let mut factor = Factor::default();
    let mut stats = Stats::default();
    let mut budget = Budget {
        used: 0,
        limit: usize::MAX,
    };
    for &key in keys {
        factor.add(key, 1, &mut budget, &mut stats).unwrap();
    }
    stats.selection.lookup.prepare(&mut factor);
    factor
}

#[test]
fn every_pause_matches_explicit_cut_across_lists() {
    let factor = axis(&[Some(7), None, Some(1), Some(4), Some(5), Some(2), Some(8)]);
    let a = factor.roster();
    for initial in 0..64u32 {
        for seq in 0..1024u32 {
            let mut implicit = Implicit::<u32> {
                seen: initial,
                ..Default::default()
            };
            let mut explicit = Window::new(Some(Guard::Finger)).unwrap();
            let mut look = Lookup::default();
            let mut stats = Stats::default();
            let mut budget = Budget { used: 0, limit: 6 };
            let mut seen = u128::from(initial);
            for arrivals in [seq, 1023] {
                let prior = seen;
                for id in 0..10 {
                    if arrivals & (1 << id) == 0 {
                        continue;
                    }
                    implicit.arrive(a, id, &mut budget, &mut stats).unwrap();
                    if let Some(k) = explicit.find(a, seen, id, &mut look) {
                        seen |= 1 << k;
                        look.issued += 1;
                    }
                    assert_eq!(implicit.deadline, id);
                    assert_eq!(u128::from(implicit.seen), seen);
                    assert_eq!(u128::from(implicit.seen & !implicit.flags), prior);
                    assert_eq!(stats.selection.lookup, look);
                    assert_eq!(
                        implicit.slots(),
                        initial.count_ones() as usize + budget.used
                    );
                }
                implicit.end();
                explicit.end();
                assert_eq!(implicit.flags, 0);
            }
            assert_eq!(implicit.seen, 63);
        }
    }
}

#[test]
fn aliases_advance_literal_only_and_cannot_spend_a_bit() {
    let factor = axis(&[Some(100), Some(200), Some(300), Some(400)]);
    let mut cursor = Implicit::<u32>::default();
    let mut stats = Stats::default();
    let mut budget = Budget { used: 0, limit: 4 };
    let discovery = Discovery::open(None, None, false, &mut budget, &mut stats).unwrap();
    let mut deadline = factor.at(0);
    deadline.literal = 350;
    cursor
        .arrive(factor.roster(), 100, &mut budget, &mut stats)
        .unwrap();
    assert!(!cursor.has(deadline, &discovery, None, &mut stats));
    let alias = Hit {
        id: 350,
        reached: Some(100),
        continuation: None,
    };
    cursor
        .register(&alias, deadline, &discovery, &mut budget, &mut stats)
        .unwrap();
    assert!(cursor.has(deadline, &discovery, None, &mut stats));
    assert_eq!((cursor.seen, cursor.flags, cursor.deadline), (1, 1, 350));
    cursor
        .arrive(factor.roster(), 375, &mut budget, &mut stats)
        .unwrap();
    let lookup = &stats.selection.lookup;
    assert_eq!(
        (lookup.comparisons, lookup.probes, lookup.issued),
        (3, 1, 1)
    );
    assert_eq!((cursor.seen, cursor.flags, cursor.deadline), (1, 7, 375));
    cursor.end();
    assert!(cursor.has(deadline, &discovery, None, &mut stats));
    assert_eq!(stats.selection.comparisons, 2);
}

#[test]
fn charge_failure_leaves_empty_suffix_and_literal_uncommitted() {
    let mut stats = Stats::default();
    let mut budget = Budget { used: 0, limit: 0 };
    let keys = (0..128).rev().map(Some).collect::<Vec<_>>();
    let factor = axis(&keys);
    let mut c = Implicit::<Lanes>::default();
    assert_eq!(
        c.arrive(factor.roster(), 127, &mut budget, &mut stats),
        Err(Failure::Budget)
    );
    assert_eq!(
        (u128::from(c.seen), u128::from(c.flags), c.deadline),
        (0, 0, 0)
    );
    budget.limit = 2;
    c.arrive(factor.roster(), 127, &mut budget, &mut stats)
        .unwrap();
    c.arrive(factor.roster(), u64::MAX, &mut budget, &mut stats)
        .unwrap();
    assert_eq!(u128::from(c.flags), u128::MAX);
    assert_eq!(c.slots(), 1);
    assert_eq!(stats.selection.lookup.empty, 1);
    c.end();
    c.arrive(factor.roster(), 0, &mut budget, &mut stats)
        .unwrap();
    c.end();
    assert_eq!(
        c.ranks(&factor).collect::<Vec<_>>(),
        vec![Some(127), Some(0)]
    );
    assert_eq!(size_of::<Implicit<u32>>(), 16);
    assert_eq!(size_of::<Implicit<u64>>(), 24);
    assert_eq!(size_of::<Implicit<Lanes>>(), 40);
}
