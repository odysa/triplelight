use super::*;
use crate::adaptive::{packed::Layout, query::fixture};

const ALL: [Delivery; 4] = [
    Delivery::Events,
    Delivery::Segments,
    Delivery::Compact,
    Delivery::Funded,
];

fn check(bytes: &[u8], edges: &[[u64; 2]], front: [Frontier; 2]) -> [Totals; 4] {
    let active = front.each_ref().map(|m| m.values().fold(0, |s, b| s | b));
    let mut decoded = 0;
    let expected = [0, 1].map(|d| {
        let mut out = Frontier::new();
        for row in edges {
            if let Some(mask) = front[d].get(&row[d]) {
                *out.entry(row[1 - d]).or_default() |= *mask;
                decoded += 1;
            }
        }
        out
    });
    let mut reads = [0; 4];
    let mut i = 0;
    let totals = ALL.map(|plan| {
        let mut out = Default::default();
        let request = Exchange {
            predicate: 17,
            front: &front,
            active,
            out: &mut out,
            plan,
        };
        let mut cost = Work::default();
        let mut b = Totals::default();
        Relation::transmit(bytes, request, &mut cost, &mut b).unwrap();
        assert_eq!(out, expected);
        assert_eq!(b.contacts + b.ordinary, decoded);
        assert_eq!(b.ordinary + b.selected, cost.decoded);
        assert_eq!(b.probes + b.hits, b.groups.iter().sum::<u64>());
        assert!(b.groups.iter().sum::<u64>() >= b.selected + u64::from(b.selected > 0));
        reads[i] = cost.read_bytes + b.writes;
        i += 1;
        b
    });
    assert!(reads[3] <= reads[1] && reads[1] <= reads[0]);
    totals
}

#[test]
fn every_three_by_three_graph_both_owners_and_all_frontier_subsets() {
    let ids = [0, 1, u64::MAX];
    let masks = Frontier::from([(0, 0xaa), (1, 0xcc), (u64::MAX, 0xf0)]);
    for bits in 1..512 {
        let rows: Vec<_> = (0..9)
            .filter(|i| bits & (1 << i) != 0)
            .map(|i| [ids[i / 3], ids[i % 3]])
            .collect();
        for major in 0..2 {
            if rows.iter().all(|r| r[1 - major] == rows[0][1 - major]) {
                continue;
            }
            let bytes = fixture::leaf(&[(17, &rows, Some((major, true)))]);
            check(&bytes, &rows, [masks.clone(), masks.clone()]);
        }
    }
}

#[test]
fn merged_carrier_runs_and_alias_tables_represent_zero_and_maximum_masks() {
    let events: Vec<_> = (0..64).flat_map(|x| [[x, x % 2], [x, 1 - x % 2]]).collect();
    let labels: Frontier = (0..64).map(|x| (x, 1u64 << x)).collect();
    let reverse = Frontier::from([(0, 1u64 << 63)]);
    for bytes in [
        fixture::linked(&events, 0, false, Layout::Cyclic),
        fixture::prescribed(&events, 0, false, Layout::Cyclic),
    ] {
        let [slots, runs, _, funded] = check(&bytes, &events, [labels.clone(), reverse.clone()]);
        assert_eq!(slots.groups, [128, 128]);
        assert_eq!(runs.groups, [64, 65]);
        assert_eq!((funded.tables, funded.hits, funded.peak), (1, 63, 2));
        let no_code = check(&bytes, &events, [labels.clone(), [(0, u64::MAX)].into()]);
        assert_eq!(no_code[2].tables, 0);
    }
}

#[test]
fn all_active_lane_widths_and_funding_bound() {
    for end in 0..64 {
        for start in 0..=end {
            let active = (u64::MAX >> (63 - end)) & (u64::MAX << start);
            for span in [1, 3, 17, 64, 128] {
                let mut w = Work::default();
                let mut b = Totals::default();
                let mut table =
                    Table::prepare(Delivery::Funded, Some((span, 128)), active, &mut b, &mut w);
                for i in 0..128 {
                    let key = i % span;
                    let value = [0, active, 1 << start, 1 << end][key % 4];
                    assert_eq!(table.fetch(key as u64, || value, &mut b, &mut w), value);
                }
                assert!(w.read_bytes + b.writes <= 16 * 128);
                assert_eq!(b.probes + b.hits, 128);
            }
        }
    }
}

#[test]
fn ignored_parts_are_validated_and_corrupt_fragments_fail() {
    let edges = [[1, 3], [1, 4], [2, 4]];
    let bytes = fixture::leaf(&[
        (0, &edges, Some((1, true))),
        (17, &edges, None),
        (18, &edges, Some((0, true))),
    ]);
    let stats = check(&bytes, &edges, [[(1, 1)].into(), [(4, 4)].into()]);
    assert!(stats.iter().all(|b| b.ignored == 6 && b.selected == 0));
    let invalid = fixture::leaf(&[
        (17, &edges, Some((0, true))),
        (18, &[[1, 1], [1, 1], [1, 2]], Some((0, true))),
    ]);
    for bad in std::iter::once(invalid.as_slice()).chain((0..bytes.len()).map(|i| &bytes[..i])) {
        let mut out = Default::default();
        let empty = Default::default();
        let q = Exchange {
            predicate: 17,
            front: &empty,
            active: [0; 2],
            out: &mut out,
            plan: Delivery::Funded,
        };
        assert!(Relation::transmit(bad, q, &mut Work::default(), &mut Totals::default()).is_err());
    }
}
