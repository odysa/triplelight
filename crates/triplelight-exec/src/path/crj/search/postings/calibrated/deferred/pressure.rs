//! Check a parked-key error and a capacity refusal at the same directory growth boundary.
use super::*;
use crate::MemoryBudget;

fn key(n: u64) -> Pair {
    (TermId(n), UNBOUND)
}

type Start<K> = fn((usize, usize), &mut Space<'_>) -> Attempt<Book<K>>;

fn park<K: Kernel>(build: Start<K>, space: &mut Space<'_>) -> Book<K> {
    let mut book = build((4, 2), space).unwrap();
    for (f, r, other) in [(0, 0, 8), (1, 1, 9), (2, 0, 10)] {
        let [left, right] = book.bid((f, r), [key(5), key(other)], space).unwrap();
        assert_eq!(
            left.take(|| Some(TermId(11))),
            Some((Some(TermId(11)), f != 0))
        );
        assert_eq!(right.take(|| None), (f == 0).then_some((None, false)));
    }
    book
}

fn check<K: Kernel>(build: Start<K>) -> u64 {
    let mut space = Space::new(None, 0, None).unwrap();
    let mut book = park(build, &mut space);
    let resident = space.peak();
    let [left, right] = book.bid((3, 1), [key(6), key(9)], &mut space).unwrap();
    assert_eq!(left.take(|| unreachable!()), None);
    assert_eq!(right.take(|| None), Some((None, false)));
    let growth = space.peak();
    assert!(growth > resident);

    for cap in [resident, growth] {
        for (root, other) in [(1, 98), (2, 9)] {
            let budget = MemoryBudget::new(cap);
            {
                let mut space = Space::new(Some(&budget), 0, None).unwrap();
                let mut book = park(build, &mut space);
                assert_eq!(budget.used(), resident);
                // A malformed reverse head must fail before growing the left lane.
                let refusal = book
                    .bid((3, root), [key(6), key(other)], &mut space)
                    .err()
                    .unwrap();
                assert_eq!(refusal, Refusal::Clock(Error::Stale));
                assert_eq!(space.peak(), resident);
                assert_eq!(budget.used(), resident);
            }
            assert_eq!(budget.used(), 0);
        }
    }

    let budget = MemoryBudget::new(resident);
    for n in [6, 5] {
        let mut space = Space::new(Some(&budget), 0, None).unwrap();
        let mut book = park(build, &mut space);
        let bid = book.bid((3, 1), [key(n), key(9)], &mut space);
        if n == 6 {
            assert_eq!(bid.err().unwrap(), Refusal::Capacity);
        } else {
            let [left, right] = bid.unwrap();
            assert_eq!(left.take(|| unreachable!()), Some((Some(TermId(11)), true)));
            assert_eq!(right.take(|| unreachable!()), None);
        }
        assert_eq!(space.peak(), resident);
    }
    assert_eq!(budget.used(), 0);
    resident
}

#[test]
fn shared_heads_reuse_the_last_byte_and_stale_heads_precede_growth() {
    let cumulative = check(Batch::new);
    let saturated = check(|counts, space| Saturated::new(counts, Plateau::All, space));
    assert!(saturated < cumulative);
}
