use super::*;

fn truth(pairs: &[[u32; 2]], objects: &[u32], reversed: bool, t: usize) -> usize {
    let n = pairs.len();
    let mut found = Mask::default();
    for (i, r) in pairs.iter().enumerate() {
        let j = if reversed { n + t - i - 1 } else { t + i };
        if let Ok(k) = pairs.binary_search(&[r[0], objects[j % n]]) {
            found.insert(k);
        }
    }
    n - found.count()
}

fn verify(pairs: &[[u32; 2]], dims: [usize; 2]) -> usize {
    let n = pairs.len();
    let ends = [0, 1].map(|i| ends(pairs, i, dims[i]));
    let mut objects: Vec<_> = pairs.iter().map(|r| r[1]).collect();
    objects.sort_unstable();
    let mut choice = None;
    for rev in [false, true] {
        let moves = repair::scores(&ends, pairs, rev);
        assert_eq!(moves.len(), n);
        for (t, m) in moves.into_iter().enumerate() {
            assert_eq!(
                m,
                truth(pairs, &objects, rev, t),
                "phase {t} orientation {rev} on {pairs:?}"
            );
            let bits = usize::BITS as usize - (n - 1).leading_zeros() as usize;
            let price = (m * bits).div_ceil(8) + usize::from(m >= 15) + usize::from(t != 0);
            let key = (price, m, t != 0, rev, t);
            if choice.is_none_or(|old| key < old) {
                choice = Some(key);
            }
        }
    }
    let (price, moved, _, reversed, turn) = choice.unwrap();
    assert_eq!(
        repair::best(pairs, &ends),
        (Offset { turn, reversed }, moved)
    );
    // Force this representation even on tiny cases where a bitmap wins.
    let marks = ends
        .iter()
        .enumerate()
        .map(|(side, s)| usize::from(s.windows(2).any(|v| v[1] - v[0] != s[1])) << side)
        .sum::<usize>();
    let shape = Shape::Aligned {
        reversed,
        shifted: turn != 0,
        marks,
        moved,
    };
    let grid = Positions::assemble(pairs, dims, ends, shape, turn);
    assert_eq!(
        grid.data.len(),
        price + n.div_ceil(8) * marks.count_ones() as usize
    );
    roundtrip(pairs, &grid);
    moved
}

#[test]
fn all_small_graphs_and_phases_even_when_occurrences_repeat() {
    for mask in 1..1u32 << 16 {
        let mut pairs: Vec<_> = (0..16)
            .filter(|i| mask & (1 << i) != 0)
            .map(|i| [i / 4, i % 4])
            .collect();
        let dims = [0, 1].map(|side| {
            let mut labels: Vec<_> = pairs.iter().map(|r| r[side]).collect();
            labels.sort_unstable();
            labels.dedup();
            for r in &mut pairs {
                r[side] = labels.binary_search(&r[side]).unwrap() as u32;
            }
            labels.len()
        });
        verify(&pairs, dims);
    }
}

#[test]
fn across_words_and_extended_counts() {
    for n in [31usize, 63, 64, 65, 127, 128, 129, 191, 192, 193, 255, 256] {
        for k in [2usize, 3, 4, 14, 15, 16, 17, 32, 65] {
            if 3 * k > n {
                continue;
            }
            let mut targets: Vec<_> = (0..n).map(|i| ((n + 7 - i) % n) as u32).collect();
            targets[..k].rotate_left(1);
            let pairs: Vec<_> = targets
                .into_iter()
                .enumerate()
                .map(|(i, o)| [i as u32, o])
                .collect();
            assert_eq!(verify(&pairs, [n, n]), k);
            let stored = Positions::build(&pairs, [n, n], Strategy::Repaired);
            assert!(matches!(roundtrip(&pairs,&stored),Shape::Aligned{moved,..} if moved==k));
        }
    }
}

#[test]
fn switched_regular_edges_and_disconnected_cycles() {
    for blocks in [1, 2] {
        for switched in [false, true] {
            let n = 64 * blocks;
            let mut pairs = Vec::new();
            for x in 0..n {
                let base = (x / 64) * 64;
                let y = match (x % 64, switched) {
                    (0, true) => [1, 33],
                    (32, true) => [0, 32],
                    (i, _) => [i, (i + 1) % 64],
                };
                for obj in y {
                    pairs.push([x as u32, (base + obj) as u32]);
                }
            }
            pairs.sort_unstable();
            let moves = verify(&pairs, [n, n]);
            assert_eq!(
                moves,
                2 * usize::from(blocks == 2) + 2 * blocks * usize::from(switched)
            );
            let stored = Positions::build(&pairs, [n, n], Strategy::Repaired);
            assert!(matches!(roundtrip(&pairs,&stored),Shape::Aligned{moved,..} if moved==moves));
        }
    }
}

#[test]
fn both_irregular_margins() {
    let mut pairs = Vec::new();
    for x in (0..128).step_by(2) {
        pairs.push([
            x,
            if x == 0 {
                64
            } else if x == 64 {
                0
            } else {
                x
            },
        ]);
        pairs.push([x + 1, x]);
        pairs.push([x + 1, x + 1]);
    }
    assert_eq!(verify(&pairs, [128, 128]), 2);
    let stored = Positions::build(&pairs, [128, 128], Strategy::Repaired);
    assert!(matches!(
        roundtrip(&pairs, &stored),
        Shape::Aligned {
            marks: 3,
            moved: 2,
            ..
        }
    ));
}

#[test]
fn clipped_mask_spans() {
    for k in 0..=LIMIT {
        let mut mask = Mask::default();
        mask.interval(k..LIMIT);
        for i in (k..LIMIT).step_by(41) {
            mask.remove(i);
        }
        let expected: Vec<_> = (k..LIMIT).filter(|i| (i - k) % 41 != 0).collect();
        let mut all = Vec::new();
        while let Some(span) = mask.span() {
            assert!(!span.is_empty());
            assert!(all.last().is_none_or(|&i| i + 1 < span.start));
            all.extend(span);
        }
        assert_eq!(all, expected);
    }
}
