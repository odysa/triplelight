use super::super::{
    tests::{check_intersections, check_lookups, sorted},
    Relation,
};
use super::*;
use crate::contract::{Index, Triple, ORDERS};

fn irregular() -> Vec<Triple> {
    let mut rows = Vec::new();
    for s in 0..13u64 {
        for p in [0, 3, 17, u64::MAX] {
            for o in 0..117u64 {
                let include = (s == 0 && p == 3)
                    || (s != 0
                        && (s * 17 + o * 11 + p % 17) % 29 <= s % 7
                        && (o / 13 + s) % 6 != 2);
                if include {
                    let row = [s, p, if o == 116 { u64::MAX } else { o * 3 }];
                    rows.extend([row, row]);
                }
            }
        }
    }
    rows
}

#[test]
fn every_three_to_seven_bit_partition_matches_its_exact_image_budget() {
    let rows = irregular();
    let reference = Relation::assemble(&rows, 0, "off");
    let n = reference.bands.edges();
    let groups = reference.bands.starts.ones();
    let source = reference.bands.unpack(7, &mut Work::default());
    let mut control = Vec::new();
    reference.write(&mut control).unwrap();
    let fixed = control.len() as u128 - 8 * Bits::stream_bytes(n);
    let mut best = control.len();
    for mask in (2..128u64).step_by(2) {
        let text = (1..7)
            .filter(|j| mask & (1 << j) != 0)
            .map(|j| j.to_string())
            .collect::<Vec<_>>()
            .join(",");
        let relation = Relation::compile::<u32>(&rows, 0, false, &text);
        assert_eq!(relation.bands.cuts(), mask);
        let mut image = Vec::new();
        relation.write(&mut image).unwrap();
        let mut expected = fixed + plan::EXTRA_BYTES;
        let mut high = 7;
        let mut upper = None;
        for j in (0..7).rev().filter(|j| *j == 0 || mask & (1 << j) != 0) {
            let count = source
                .1
                .windows(2)
                .map(|span| {
                    let row = &source.0[span[0] as usize..span[1] as usize];
                    1 + row.windows(2).filter(|p| p[0] >> j != p[1] >> j).count()
                })
                .sum();
            upper.get_or_insert(count);
            expected += Bits::stream_bytes(count) * (high - j + 1) as u128;
            high = j;
        }
        expected += Excess::bytes(groups, n - upper.unwrap());
        assert_eq!(image.len() as u128, expected);
        best = best.min(image.len());
        let opened = Relation::open(&image).unwrap();
        let mut again = Vec::new();
        opened.write(&mut again).unwrap();
        assert_eq!(image, again);
        let mut w = Work::default();
        assert_eq!(source, opened.bands.unpack(7, &mut w));
        for r in 0..groups {
            let packets = opened.bands.starts.group(r, &mut w);
            assert_eq!(
                opened.bands.weight(packets, &mut w),
                reference.bands.starts.group(r, &mut w).len()
            );
        }
        for x in 0..117 {
            let all = opened.bands.map(0..opened.bands.starts.len(), x, &mut w);
            let mut owners = Vec::new();
            for r in 0..groups {
                let span = reference.bands.starts.group(r, &mut w);
                let packet = opened.bands.starts.group(r, &mut w);
                let count = reference.bands.map(span, x, &mut w).len();
                let lo = opened.bands.boundary(packet.start, x, &mut w);
                let hi = opened.bands.boundary(packet.end, x, &mut w);
                assert_eq!(lo, all.start + owners.len());
                assert_eq!(hi - lo, count);
                owners.extend(std::iter::repeat_n(r, count));
            }
            assert_eq!(
                owners,
                all.map(|y| opened.bands.owner(y, &mut w))
                    .collect::<Vec<_>>()
            );
        }
    }
    let chosen = Relation::compile::<usize>(&rows, 0, false, "optimal");
    let mut image = Vec::new();
    chosen.write(&mut image).unwrap();
    assert_eq!(image.len(), best);
}

#[test]
fn arbitrary_ranges_and_mixed_tail_joins_survive_nonuniform_packets() {
    let rows = irregular();
    let queries = [
        [0, 3, 0],
        [0, 3, u64::MAX],
        [2, 0, 9],
        [3, 17, 171],
        [5, u64::MAX, 3],
        [99, 3, 0],
    ];
    for plan in ["1", "2,4,6", "1,2,3,4,5,6", "6", "optimal"] {
        let index = Relation::assemble(&rows, 0, plan);
        let mut image = Vec::new();
        index.write(&mut image).unwrap();
        let index = Relation::open(&image).unwrap();
        for order in ORDERS {
            let reference = sorted(&rows, order);
            for row in queries {
                check_lookups(&index, &reference, order, row);
            }
        }
        check_intersections(&index, &rows, &queries);
    }
}

#[test]
fn incomplete_lower_digits_never_certify_the_whole_range() {
    let mut rows = Vec::new();
    for i in 0..4096u64 {
        rows.push([0, 7, i]);
        if i % 2 == 0 {
            rows.push([1, 7, i]);
        } else {
            rows.push([2, 7, i]);
        }
    }
    rows.sort_unstable();
    for policy in ["1", "9", "1,3,5,7,9,11", "optimal"] {
        let index = Relation::assemble(&rows, 0, policy);
        let q = |s| (ORDERS[0], [s, 7]);
        let mut w = Work::default();
        assert_eq!(index.intersect_count(q(0), q(1), &mut w), 2048);
        assert!(w.read_bytes < 1024);
        assert_eq!(index.intersect_count(q(1), q(2), &mut w), 0);
        assert_eq!((w.decoded, w.sorted, w.buffered), (0, 0, 0));
    }
}
