use super::*;
use crate::adaptive::{Policy, Strategy};

fn verify(
    edges: &[[u32; 2]],
    dims: [usize; 2],
    bits: u8,
    anchored: bool,
    cap: usize,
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
                verify(&edges, dims, bits, anchored, 1 << 20);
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
