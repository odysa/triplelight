mod paths;
mod reprice;
use super::{LastPair, Layout, Row, SpillGrowth, Tag, TermId, apply};
use crate::{Interrupt, MemoryBudget, limits::Interrupted};
use std::{
    cell::Cell,
    panic::{AssertUnwindSafe, catch_unwind},
};

/// Enumerate actual transitions at each capacity, without using the
/// inverted movement ceilings or either binary search.
fn enumerate(width: usize, net: u128, c: u128) -> u128 {
    let d = (width * size_of::<TermId>()) as u128;
    let row = size_of::<Row>() as u128;
    let tag = size_of::<Tag>() as u128;
    let slot = d + row + tag;
    let free = net.saturating_sub(slot * c);
    let reader = (free / 8).clamp(4096, 65536) + 8 * (width as u128 + 1) + 2 * (24 + d);
    if free < reader {
        return 0;
    }
    let room = net - reader;
    let fits = |j: u128| {
        let move_first =
            |x: u128, y: u128| slot * c + x * j <= room && (d + y) * c + (x + y) * j <= room;
        move_first(row, tag) || move_first(tag, row)
    };
    (c + 1..=room / slot).rfind(|&j| fits(j)).unwrap_or(c)
}

#[test]
fn logarithmic_plan_agrees_with_every_capacity_on_a_grid_around_both_clamps() {
    let (mut cases, mut replacements, mut denied, mut interior) = (0, 0, 0, 0);
    for width in [1usize, 3, 12, 128, 1024, 4096] {
        let layout = Layout::new(width);
        let slot = layout.slot();
        let headers = layout.headers();
        for slots in [4u128, 8, 17, 32, 61, 128] {
            for allowance in [0, slots / 2, slots - 1, slots] {
                for skew in [0, headers - 1] {
                    let available = allowance * headers + skew;
                    let total = slot * slots + available;
                    let mut nets = vec![total.saturating_sub(24 + 8 * width as u128)];
                    for free in [4095, 4224, 32767, 32768, 32769, 524287, 524288, 524289] {
                        nets.push((slots / 2) * slot + free);
                    }
                    for net in nets {
                        if net + 24 > total {
                            continue;
                        }
                        let Some(pair) =
                            LastPair::new(total, width, (1, Some((total - net - 24) as u64)))
                        else {
                            continue;
                        };
                        let score: Vec<_> = (0..=slots).map(|c| enumerate(width, net, c)).collect();
                        let at = |n: u128| score[n as usize];
                        for c in 0..=slots {
                            assert_eq!(pair.reach(c), at(c), "w={width} net={net} c={c}");
                        }
                        for rows in 1..=slots {
                            cases += 1;
                            let mut best = None;
                            let mut ideal = None;
                            for c in rows..slots {
                                if at(c) <= at(slots) {
                                    continue;
                                }
                                if ideal.is_none_or(|x| at(c) > at(x)) {
                                    ideal = Some(c);
                                }
                                if headers * c <= available && best.is_none_or(|x| at(c) > at(x)) {
                                    best = Some(c);
                                }
                            }
                            let answer =
                                pair.path(SpillGrowth::Contract, rows, slots, available, 0);
                            assert!(answer[1].is_none());
                            let answer = answer[0];
                            assert_eq!(
                                answer,
                                best.or(ideal),
                                "w={width} net={net} rows={rows} cap={slots} free={available}"
                            );
                            replacements += usize::from(best.is_some());
                            denied += usize::from(best.is_none() && ideal.is_some());
                            interior += usize::from(best.is_some_and(|c| c > rows));
                        }
                    }
                }
            }
        }
    }
    assert!(replacements > 0 && denied > 0 && interior > 0);
    eprintln!("contract-grid {cases} {replacements} {denied} {interior}");
}

#[test]
fn a_larger_reader_can_make_an_interior_target_strictly_better_than_either_endpoint() {
    let pair = LastPair::new(64049, 3, (185, None)).unwrap();
    assert_eq!(pair.reach(514), 535);
    assert_eq!(pair.reach(258), 694);
    assert_eq!(
        pair.path(SpillGrowth::Contract, 258, 514, 64049 - 72 * 514, 0)[0],
        Some(298)
    );
    assert_eq!(pair.reach(297), 698);
    assert_eq!(pair.reach(298), 699);
    assert!(LastPair::new(u64::MAX as u128, usize::MAX, (u64::MAX, None)).is_none());
    assert!(LastPair::new(u64::MAX as u128, 3, (u64::MAX, Some(1))).is_none());
    assert!(LastPair::new(u64::MAX as u128, 3, (1, Some(u64::MAX))).is_none());
    let max = LastPair::new(u64::MAX as u128, 3, (1, None)).unwrap();
    assert_eq!(max.reach(1), isize::MAX as u128 / 72);
}

fn contents(rows: usize, capacity: usize) -> (Vec<Row>, Vec<Tag>) {
    let mut output = Vec::with_capacity(capacity);
    let mut tags = Vec::with_capacity(capacity);
    for i in 0..rows {
        output.push(vec![TermId(i as u64); 3]);
        tags.push(((rows - i) as u64, i as u64, i));
    }
    (output, tags)
}

#[test]
fn refused_or_failed_replacements_retain_both_original_arrays_and_payloads() {
    for (slots, count, index) in [(514, 513, 185), (551, 510, 64)] {
        for policy in [
            SpillGrowth::Contract,
            SpillGrowth::DenyRows,
            SpillGrowth::DenyTags,
        ] {
            let budget = MemoryBudget::new(64049)
                .with_accounting()
                .test_spill_growth(policy);
            let mut held = budget.try_charge(72 * slots as u64).unwrap();
            let (mut rows, mut tags) = contents(count, slots);
            let pointers: Vec<_> = rows.iter().map(Vec::as_ptr).collect();
            let before = (rows.as_ptr(), tags.as_ptr());
            let result = apply(
                &budget,
                &mut held,
                (&mut rows, &mut tags),
                slots,
                3,
                (index, index, None),
                0,
                &|| {},
            );
            let r = budget.report().unwrap();
            let bytes = count as u64 * 48;
            let denied = count == 510;
            let success = !denied && policy == SpillGrowth::Contract;
            assert_eq!(r.spill_replacement_requested_bytes, bytes);
            assert_eq!(r.spill_replacement_denied_bytes, bytes * u64::from(denied));
            assert_eq!(
                r.spill_replacement_failed_bytes,
                bytes * u64::from(!denied && !success)
            );
            assert_eq!(
                r.spill_replacement_committed_bytes,
                bytes * u64::from(success)
            );
            assert_eq!(r.refusals, u64::from(denied));
            assert_eq!(r.refused_bytes, bytes * u64::from(denied));
            assert_eq!(
                r.peak_reserved_bytes,
                72 * slots as u64 + bytes * u64::from(!denied)
            );
            assert_eq!(result, if success { count } else { slots });
            assert_eq!(budget.used(), 72 * result as u64);
            assert_eq!(held.bytes(), budget.used());
            assert_eq!(rows.capacity(), result);
            assert_eq!(tags.capacity(), result);
            if !success {
                assert_eq!((rows.as_ptr(), tags.as_ptr()), before);
            }
            assert!(rows.iter().map(Vec::as_ptr).eq(pointers));
            assert_eq!((rows, tags), contents(count, slots));
            drop(held);
            assert_eq!(budget.used(), 0);
            assert_eq!(budget.try_charge(64049).unwrap().bytes(), 64049);
        }
    }
}

#[test]
fn interruption_after_four_thousand_moves_releases_output_and_metadata() {
    let budget = MemoryBudget::new(1_600_000)
        .with_accounting()
        .with_contracting_spill_growth();
    let stop = Interrupt::new();
    let polls = Cell::new(0);
    let result = catch_unwind(AssertUnwindSafe(|| {
        let _metadata = budget.try_charge(40).unwrap();
        let mut held = budget.try_charge(72 * 16384).unwrap();
        let (mut rows, mut tags) = contents(8192, 16384);
        apply(
            &budget,
            &mut held,
            (&mut rows, &mut tags),
            16384,
            3,
            (185, 185, None),
            0,
            &|| {
                if budget.report().unwrap().spill_replacement_requested_bytes > 0 {
                    polls.set(polls.get() + 1);
                    if polls.get() == 2 {
                        stop.cancel();
                    }
                }
                stop.check();
            },
        );
    }));
    assert!(result.unwrap_err().is::<Interrupted>());
    let r = budget.report().unwrap();
    assert_eq!(polls.get(), 2);
    assert_eq!(r.reserved_bytes, 0);
    assert_eq!(r.unwound_bytes, 40 + 72 * 16384 + 48 * 8192);
    assert_eq!(r.spill_replacement_requested_bytes, 48 * 8192);
    assert_eq!(r.spill_replacement_committed_bytes, 0);
    assert_eq!(r.refusals, 0);
}
