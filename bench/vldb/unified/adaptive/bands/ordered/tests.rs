use super::*;
use crate::adaptive::{Policy, Strategy};

fn verify(
    edges: &[[u32; 2]],
    dims: [usize; 2],
    bits: u8,
    anchored: bool,
    cap: usize,
) -> [Space; 2] {
    verify_rule(edges, dims, bits, anchored, cap, BandRule::Edges)
}

fn verify_rule(
    edges: &[[u32; 2]],
    dims: [usize; 2],
    bits: u8,
    anchored: bool,
    cap: usize,
    rule: BandRule,
) -> [Space; 2] {
    let policy = Policy {
        strategy: if anchored {
            Strategy::Anchors
        } else {
            Strategy::Bands
        },
        band_bits: Some(bits),
        ..Default::default()
    };
    let b = Bands::build(dims, edges.to_vec(), policy, |_, _| 1);
    [0, 1].map(|side| {
        let mut answers = vec![Vec::new(); dims[side]];
        for row in edges {
            answers[row[side] as usize].push(row[1 - side] as usize);
        }
        let mut w = Work::default();
        let mut space = Space {
            limit: cap,
            rule,
            ..Default::default()
        };
        let mut scan = BandCursor::new(&b, side, dims, edges.len(), true);
        for (i, expected) in answers.into_iter().enumerate() {
            scan.begin(i, &mut w, &mut space);
            let actual: Vec<_> = std::iter::from_fn(|| scan.next(&mut w, &mut space)).collect();
            assert_eq!(
                actual, expected,
                "side {side} rank {i}, b={bits} anchored={anchored}"
            );
        }
        scan.release(&mut space);
        assert_eq!(space.live, 0);
        assert!(space.peak <= cap);
        assert!(space.search_reads <= space.search_entries);
        assert!(space.local_reads <= edges.len() as u64);
        assert!(space.links <= edges.len() as u64);
        assert!(space.holes <= space.links);
        assert!(space.changes <= space.crossed && space.crossed <= space.bits);
        if cap >= 1 << 20 {
            assert_eq!(space.fallback, 0);
            if side == 1 {
                assert_eq!(space.bits, ((edges.len() - 1) >> b.tags.shift()) as u64);
                assert_eq!(space.peak, 8 * space.bits.div_ceil(64) as usize);
                assert_eq!(space.segments, b.targets.len() as u64);
            }
        }
        space
    })
}

#[test]
fn ordered_segments_and_reverse_prepend_cover_every_three_by_three_relation() {
    for mask in 1..512 {
        let mut edges: Vec<_> = (0..9)
            .filter(|x| mask & (1 << x) != 0)
            .map(|x| [x / 3, x % 3])
            .collect();
        let dims = [0, 1].map(|side| {
            let mut labels: Vec<_> = edges.iter().map(|e| e[side]).collect();
            labels.sort_unstable();
            labels.dedup();
            for row in &mut edges {
                row[side] = labels.binary_search(&row[side]).unwrap() as u32;
            }
            labels.len()
        });
        for anchored in [true, false] {
            for bits in 0..3 {
                for rule in [
                    BandRule::Edges,
                    BandRule::Full,
                    BandRule::Missing,
                    BandRule::Search,
                ] {
                    verify_rule(&edges, dims, bits, anchored, 1 << 20, rule);
                }
            }
        }
    }
}

#[test]
fn ragged_rows_odd_boundaries_and_refused_scratch() {
    let mut edges = Vec::new();
    for i in 0..1027 {
        for j in 0..67 {
            if j == i % 67 || (71 * i + 31 * j) % 17 < 3 || i == 50 {
                edges.push([i, j]);
            }
        }
    }
    for anchored in [true, false] {
        for bits in 0..=10 {
            let full = verify(&edges, [1027, 67], bits, anchored, 1 << 20);
            let zero = verify(&edges, [1027, 67], bits, anchored, 0);
            if bits > 0 {
                assert!(full[0].links >= 1024);
                assert!(zero[0].refused > 0 && zero[0].fallback >= 1024);
            } else {
                assert_eq!(full[0].direct, 1027);
            }
            if full[1].bits != 0 {
                assert_eq!(zero[1].fallback, 67);
            }
            verify(&edges, [1027, 67], bits, anchored, 257);
        }
    }
}

#[test]
fn too_many_bits_falls_back_even_with_space() {
    // 65,536 slots and targets require 17 + 16 bits.
    let edges: Vec<_> = (0..65536).map(|x| [x / 32768, x]).collect();
    let got = verify(&edges, [2, 65536], 1, true, 1 << 19);
    assert_eq!((got[0].oversized, got[0].fallback), (1, 2));
    assert_eq!(got[1].fallback, 0);
}

#[test]
fn missing_intervals_and_occupied_intervals_partition_the_domain() {
    use super::super::stream::Writer;
    for h in 1..=12 {
        for mask in 1u32..(1 << h) {
            let expected: Vec<_> = (0..h).filter(|i| mask & (1 << i) != 0).collect();
            let mut writer = Writer::new(4, expected.len() + 61);
            for (idx, &row) in expected.iter().enumerate() {
                writer.push(idx + 61, row, idx + 1 == expected.len());
            }
            let data = writer.finish_known(1);
            for rule in [BandRule::Missing, BandRule::Search] {
                let mut space = Space {
                    rule,
                    ..Default::default()
                };
                let mut segment = Segment::new(61..61 + expected.len(), h, &mut space);
                let mut w = Work::default();
                let mut got = Vec::new();
                let mut skipped = Vec::new();
                while !segment.done() {
                    let (present, absent) = segment.split(&data, &mut w, &mut space);
                    assert!(!present.is_empty() || !absent.is_empty());
                    got.extend(present);
                    skipped.extend(absent);
                }
                assert_eq!(got, expected);
                assert!(skipped
                    .into_iter()
                    .eq((0..h).filter(|i| mask & (1 << i) == 0)));
                assert!(space.local_reads <= expected.len() as u64);
                assert_eq!(w.read_bytes, 32 * space.local_reads);
                assert!(space.search_calls <= (h - expected.len()) as u64);
                assert!(space.search_reads <= space.search_entries);
            }
        }
    }
}

#[test]
fn partial_last_band_and_closed_segments_in_both_directions() {
    let edges: Vec<_> = (0..1031)
        .flat_map(|i| {
            (0..37)
                .filter(move |&j| j == 0 || i % 91 != j)
                .map(move |j| [i, j])
        })
        .collect();
    for anchored in [true, false] {
        for bits in 0..=10 {
            let full = verify_rule(&edges, [1031, 37], bits, anchored, 1 << 20, BandRule::Full);
            let omit = verify_rule(
                &edges,
                [1031, 37],
                bits,
                anchored,
                1 << 20,
                BandRule::Missing,
            );
            let search = verify_rule(
                &edges,
                [1031, 37],
                bits,
                anchored,
                1 << 20,
                BandRule::Search,
            );
            for side in [0, 1] {
                assert!(omit[side].links <= full[side].links);
                assert!(search[side].local_reads <= omit[side].local_reads);
                assert!(omit[side].local_reads <= full[side].local_reads);
                if bits >= 8 {
                    assert!(search[side].search_entries > 0);
                }
            }
        }
    }
}

#[test]
fn complete_groups_need_no_forward_scratch_even_at_zero_budget() {
    let edges: Vec<_> = (0..145)
        .flat_map(|i| (0..33).map(move |j| [i, j]))
        .collect();
    for rule in [BandRule::Full, BandRule::Missing, BandRule::Search] {
        let [forward, _] = verify_rule(&edges, [145, 33], 6, true, 0, rule);
        assert_eq!(
            (forward.local_reads, forward.fallback, forward.peak),
            (0, 0, 0)
        );
        assert_eq!((forward.full_groups, forward.full_slots), (3, 4785));
    }
}

#[test]
fn missing_ordinals_fit_even_when_positive_ordinals_exceed_the_word() {
    let edges: Vec<_> = (0..16)
        .flat_map(|x| {
            (0..32768)
                .filter(move |&y| x != y % 16)
                .map(move |y| [x, y])
        })
        .collect();
    let dims = [16, 32768];
    let cap = 4 * (16 + 32768);
    let [original, _] = verify(&edges, dims, 4, true, cap);
    assert_eq!((original.oversized, original.fallback), (1, 16));
    let [short, _] = verify_rule(&edges, dims, 4, true, cap - 1, BandRule::Search);
    assert_eq!((short.refused, short.fallback), (1, 16));
    let [forward, reverse] = verify_rule(&edges, dims, 4, true, cap, BandRule::Search);
    assert_eq!(
        (forward.peak, forward.fallback, forward.holes),
        (cap, 0, 32768)
    );
    for scan in [forward, reverse] {
        assert_eq!(scan.search_entries, 491520);
        assert_eq!(scan.search_reads, 4 * 32768);
    }
}
