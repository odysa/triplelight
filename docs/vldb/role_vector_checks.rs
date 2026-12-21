use super::*;

#[test]
fn shifts_agree_with_direct_pair_count() {
    // Exercise duplicate-free ranks on both sides of each threshold.
    let mut state = 13_u64;
    for len in 1..=127 {
        for pattern in 0..8 {
            let mut order = Vec::new();
            for i in 0..len {
                state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
                let special = match pattern {
                    0 => true,
                    1 => false,
                    2 => i % 2 == 0,
                    _ => (state >> 32) % 8 < pattern,
                };
                order.insert(state as usize % (i + 1), (i, special));
            }
            let mut bill: [Traffic; 3] = Default::default();
            movements(&order, &mut bill);
            for (cut, row) in CUT.into_iter().zip(bill) {
                let mut total = 0;
                for (i, &(key, special)) in order.iter().take(cut).enumerate() {
                    for &(earlier, group) in &order[..i] {
                        if group == special && ((earlier < key) == special) {
                            total += if special { 3 } else { 1 };
                        }
                    }
                }
                assert_eq!(row.shifts, total);
            }
        }
    }
}

#[test]
fn growth_and_lift_match_short_binary_histories() {
    for mask in 0..(1 << 13) {
        for cut in [3, 8, 13] {
            let mut store = Store::default();
            let mut bill = Traffic::default();
            let (mut old, mut count, mut used, mut copied, mut grows) = (0, 0, 0, 0, 0);
            for n in 1..=13 {
                let extra = (mask >> (n - 1)) & 1;
                count += extra;
                let overlap = store.insert(n, count, 3, cut, &mut bill);
                let before = old;
                let moved = if n > cut {
                    used = 3 * n;
                    old = 3 * capacity(n);
                    n == cut + 1
                } else {
                    let demand = used + 1 + 2 * extra;
                    let need = demand > old;
                    if need {
                        copied += used;
                        grows += 1;
                        old = 1;
                        while old < demand {
                            old *= 2;
                        }
                        old = old.min(3 * capacity(n));
                    }
                    used = demand;
                    need
                };
                assert_eq!(overlap, if moved { before } else { 0 });
                assert_eq!((store.used, store.slots), (used, old));
                assert_eq!((bill.grows, bill.copies), (grows, copied));
                assert_eq!(bill.transfers, if n > cut { cut } else { 0 });
                assert!(copied < 12 * n);
            }
        }
    }
}
