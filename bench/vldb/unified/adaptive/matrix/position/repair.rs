//! Count covered distinct pairs for all phases and both directions.
//! A residual assignment reroutes exactly the uncovered occurrences.
use super::{fit::Offset, mask::width};
use std::ops::Range;

pub(super) const EXTENDED: usize = 15;

pub(super) fn bytes(n: usize, moved: usize) -> usize {
    (moved * width(n)).div_ceil(8) + usize::from(moved >= EXTENDED)
}

pub(super) fn scores(ends: &[Vec<usize>; 2], pairs: &[[u32; 2]], reversed: bool) -> Vec<usize> {
    let [a, b] = ends;
    let n = pairs.len();
    let mut deltas = vec![0i32; n + 1];
    for &[s, o] in pairs {
        let (s, o) = (s as usize, o as usize);
        // The shifts covering this pair form [lo, lo+len) on the circle.
        // The image may cover this pair more than once. Count it only once.
        let len = (a[s + 1] - a[s] + b[o + 1] - b[o] - 1).min(n);
        let lo = if reversed {
            (a[s] + b[o] + 1) % n
        } else {
            (n + b[o] + 1 - a[s + 1]) % n
        };
        let hi = lo + len;
        deltas[lo] += 1;
        deltas[hi.min(n)] -= 1;
        if hi > n {
            deltas[0] += 1;
            deltas[hi - n] -= 1;
        }
    }
    let mut covered = 0;
    deltas[..n]
        .iter()
        .map(|&d| {
            covered += d;
            n - covered as usize
        })
        .collect()
}

/// Byte cost first. An unshifted image sometimes wins even with a larger support.
pub(super) fn best(pairs: &[[u32; 2]], ends: &[Vec<usize>; 2]) -> (Offset, usize) {
    let n = pairs.len();
    let mut choice = None;
    for reversed in [false, true] {
        for (turn, moved) in scores(ends, pairs, reversed).into_iter().enumerate() {
            let extra = usize::from(turn != 0);
            let key = (bytes(n, moved) + extra, moved, extra, reversed, turn);
            if choice.is_none_or(|old| key < old) {
                choice = Some(key);
            }
        }
    }
    let (_, moved, _, reversed, turn) = choice.unwrap();
    (Offset { turn, reversed }, moved)
}

fn witness(a: Range<usize>, b: Range<usize>, f: Offset, n: usize) -> Option<usize> {
    let lo = f.start(0, a.start, a.end, n);
    let j = lo.max(b.start);
    let y = if j < b.end && j < lo + a.len() {
        j
    } else if n + b.start < lo + a.len() {
        b.start
    } else {
        return None;
    };
    Some(f.start(1, y, y + 1, n))
}

/// Return a canonical forward cycle list for the unmatched slots.
/// A slot x in that list takes the object of its successor y, i.e. f(y).
fn support(pairs: &[[u32; 2]], ends: &[Vec<usize>; 2], f: Offset, moved: usize) -> Vec<usize> {
    let [a, b] = ends;
    let n = pairs.len();
    let mut used = vec![false; n];
    let mut missing = Vec::with_capacity(moved);
    for &[s, o] in pairs {
        let (s, o) = (s as usize, o as usize);
        if let Some(i) = witness(a[s]..a[s + 1], b[o]..b[o + 1], f, n) {
            debug_assert!(!used[i]);
            used[i] = true;
        } else {
            missing.push((s, o));
        }
    }
    debug_assert_eq!(missing.len(), moved);
    // Remaining row and column capacities exactly match the missing pairs.
    let mut subjects = a.clone();
    let mut objects = b.clone();
    let mut inv = vec![n; n];
    for (s, o) in missing {
        let x = &mut subjects[s];
        while used[*x] {
            *x += 1;
        }
        let j = &mut objects[o];
        let y = loop {
            let candidate = f.start(1, *j, *j + 1, n);
            *j += 1;
            if !used[candidate] {
                break candidate;
            }
        };
        debug_assert_ne!(*x, y);
        inv[y] = *x;
        *x += 1;
    }
    // Visit cycles in descending maximum order, backwards, each maximum
    // last. Reversing makes each maximum a new left-to-right record.
    let mut list = Vec::with_capacity(moved);
    for leader in (0..n).rev() {
        let mut x = leader;
        while inv[x] != n {
            x = std::mem::replace(&mut inv[x], n);
            list.push(x);
        }
    }
    list.reverse();
    debug_assert_eq!(list.len(), moved);
    list
}

pub(super) fn write(
    data: &mut [u8],
    pairs: &[[u32; 2]],
    ends: &[Vec<usize>; 2],
    f: Offset,
    moved: usize,
) {
    let bits = width(pairs.len());
    for (i, slot) in support(pairs, ends, f, moved).into_iter().enumerate() {
        let bit = i * bits;
        let packed = (slot << (bit % 8)) as u16;
        data[bit / 8] |= packed as u8;
        if bit % 8 + bits > 8 {
            data[bit / 8 + 1] |= (packed >> 8) as u8;
        }
    }
}
