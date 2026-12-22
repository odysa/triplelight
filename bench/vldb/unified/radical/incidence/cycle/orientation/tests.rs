use super::*;
use std::collections::BTreeSet;
use Orientation::{Even, Posting, Subject};

fn cycles(p: &[u64]) -> Vec<Vec<usize>> {
    let mut seen = vec![false; p.len()];
    let mut groups = vec![];
    for a in 0..p.len() {
        if seen[a] {
            continue;
        }
        let mut nodes = vec![];
        let mut i = a;
        while !seen[i] {
            seen[i] = true;
            nodes.push(i);
            i = p[i] as usize;
        }
        assert_eq!(a, i);
        groups.push(nodes);
    }
    groups
}

// Rebuild the whole permutation from independent cycle lists.
// No packed columns, shortcut links or inverse routine used.
fn physical(cycles: &[Vec<usize>], policy: Orientation) -> Vec<u64> {
    let mut raw = vec![u64::MAX; cycles.iter().map(Vec::len).sum()];
    for mut ring in cycles.iter().cloned() {
        for gap in ring.chunks_mut(STRIDE) {
            if policy == Subject || policy == Even && gap[0] % 2 == 0 {
                gap[1..].reverse();
            }
        }
        for (&x, &y) in ring.iter().zip(ring.iter().cycle().skip(1)) {
            raw[x] = y as u64;
        }
    }
    raw
}
fn changed(before: &[u64], after: &[u64]) -> (usize, u64, u64) {
    let mut lines = BTreeSet::new();
    let width = usize::BITS - before.len().saturating_sub(1).leading_zeros();
    let (mut fields, mut bytes) = (0, 0);
    for (i, (a, b)) in before.iter().zip(after).enumerate() {
        let mut words = BTreeSet::new();
        for t in 0..width {
            if (a ^ b) & (1 << t) != 0 {
                let bit = i * width as usize + t as usize;
                words.insert(bit / 64);
                lines.insert(bit / 512);
            }
        }
        fields += usize::from(!words.is_empty());
        bytes += 8 * words.len() as u64;
    }
    (fields, bytes, lines.len() as u64)
}

fn verify(p: &[u64]) {
    let mut col = Column::new(p);
    let table = Shortcuts::build(&col).unwrap();
    let mut state = State::default();
    let groups = cycles(p);
    let mut old = p.to_vec();
    let mut w = Work::default();
    for target in [
        Posting, Even, Subject, Posting, Subject, Even, Even, Posting,
    ] {
        let before = state.layout;
        let receipt = table.orient(&mut state, &mut col, target);
        table.verify(&col).unwrap();
        let now = physical(&groups, target);
        let writes = changed(&old, &now);
        assert_eq!((receipt.fields, receipt.writes, receipt.lines), writes);
        let bits = p.len().div_ceil(64) * 8;
        assert_eq!(receipt.resident, bits * usize::from(target == Even));
        assert!(receipt.peak <= 2 * bits + 8 * col.bytes().div_ceil(4096) as usize);
        if before == target {
            assert_eq!(
                receipt.scratch_reads + receipt.reads + receipt.tag_writes,
                0
            );
        }
        for (i, &j) in p.iter().enumerate() {
            assert_eq!(col.get(i, &mut w), now[i]);
            assert_eq!(table.outgoing(&state, &col, i, &mut w), j as usize);
            assert_eq!(table.incoming(&state, &col, j as usize, &mut w), i);
        }
        old = now;
    }
    assert!(col == Column::new(p));
}

#[test]
fn every_permutation_through_eight() {
    fn enumerate(p: &mut [u64], i: usize) {
        if i == p.len() {
            return verify(p);
        }
        for j in i..p.len() {
            p.swap(i, j);
            enumerate(p, i + 1);
            p.swap(i, j);
        }
    }
    for n in 0..=8 {
        enumerate(&mut (0..n).collect::<Vec<_>>(), 0);
    }
}

#[test]
fn all_gap_lengths_and_nontrivial_anchor_orders() {
    for n in STRIDE..=257 {
        let mut nodes = (0..n).collect::<Vec<_>>();
        for i in 1..n {
            nodes.swap(i, (i * i + n * 31) % n);
        }
        let ring = physical(&[nodes.clone()], Posting);
        verify(&ring);
        let many = physical(
            &nodes
                .chunks(n / 3 + 1)
                .map(<[_]>::to_vec)
                .collect::<Vec<_>>(),
            Posting,
        );
        verify(&many);
    }
}

#[test]
fn one_segment_and_its_adjacent_marks_are_separately_addressable() {
    let mut cycle = (0..67).collect::<Vec<_>>();
    cycle.swap(16, 17);
    cycle.swap(48, 49);
    let p = physical(&[cycle], Posting);
    let mut col = Column::new(&p);
    let table = Shortcuts::build(&col).unwrap();
    let mut state = State::default();
    let receipt = table.orient(&mut state, &mut col, Even);
    assert_eq!(receipt.gaps, 5);
    assert_eq!(receipt.switched, 3);
    assert_eq!(receipt.fields, 35);
    verify(&p);
}
