//! Point inversion and grouped scatter over an already admitted lane.
use crate::{
    buckets::NONE,
    index::{Access, Raw},
};

// Deliver (raw PSO slot, local posting ordinal) exactly once per segment edge.
// With checked=false, the final edge may be deduced from the admitted bound.
pub(crate) fn invert(
    raw: &Raw<'_>,
    a: &Access<'_>,
    x: usize,
    checked: bool,
    mut emit: impl FnMut(usize, usize),
) -> (usize, usize) {
    assert!(x < raw.len());
    let mut current = a.rotate(x);
    let mut jumped = false;
    for i in 0..a.step() {
        if !jumped && let Some(previous) = a.prev(current) {
            current = previous;
            jumped = true;
        }
        if !checked && i + 1 == a.step() {
            emit(x, current);
            return (current, i);
        }
        let y = raw.get(current);
        emit(y, current);
        if x == y {
            return (current, i + 1);
        }
        current = a.rotate(y);
    }
    panic!("landmark gap exceeds admission");
}

// Reconstruct by segment walks rather than scanning the forward fields.
pub(crate) fn reconstruct(
    raw: &Raw<'_>,
    a: &Access<'_>,
    checked: bool,
) -> (Vec<usize>, usize, usize) {
    let mut map = vec![NONE; raw.len()];
    let mut touched = 0;
    let mut reads = 0;
    for target in 0..map.len() {
        if map[target] != NONE {
            continue;
        }
        let (p, h) = invert(raw, a, target, checked, |key, i| {
            assert_eq!(map[key], NONE, "overlapping segments");
            map[key] = i;
        });
        assert_eq!(map[target], p);
        touched += 1;
        reads += h;
    }
    assert!(reads <= raw.len());
    (map, touched, reads)
}

pub(crate) fn cross(raw: &Raw<'_>, a: &Access<'_>, inverse: &[usize]) -> (usize, usize, usize) {
    let n = raw.len();
    let (full, touched, reads) = reconstruct(raw, a, true);
    assert_eq!(reads, n);
    assert!(full.as_slice() == inverse);
    let mut probes = 0;
    let mut sum = 0;
    let step = n.div_ceil(32);
    for i in (0..n).step_by(step).chain([n / 2, n - 1]) {
        let (answer, k) = invert(raw, a, i, true, |_, _| {});
        assert_eq!(answer, inverse[i]);
        let (other, h) = invert(raw, a, i, false, |_, _| {});
        assert_eq!(other, answer);
        assert_eq!(h, k.min(a.step() - 1));
        probes += 1;
        sum += k;
    }
    (touched, probes, sum)
}
