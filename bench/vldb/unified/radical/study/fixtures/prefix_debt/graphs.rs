use super::tapes::*;

fn exhaustive(out: &[Mask], counts: &mut Cases) {
    let back = transpose(out);
    let answer = closure(out);
    let p = first(out, &back, true);
    let u = first(out, &back, false);
    let active = out
        .iter()
        .enumerate()
        .filter(|(_, row)| **row != 0)
        .fold(0, |a, (i, _)| a | bit(i));
    assert_eq!(u & !p, 0);
    assert_eq!(p & !active, 0);
    let full = make(out, &back, Mask::MAX, [0, 0]);
    let original = make(out, &back, active, [Mask::MAX; 2]);
    let filtered = make(out, &back, p, [Mask::MAX; 2]);
    for l in 1..bit(out.len()) {
        for r in 1..bit(out.len()) {
            let compact = make(out, &back, p, [r, l]);
            let order = ids(l)
                .flat_map(|i| ids(r).map(move |j| [i, j]))
                .collect::<Vec<_>>();
            let reverse = order.iter().rev().copied().collect::<Vec<_>>();
            let mut interleave = order.iter().step_by(2).copied().collect::<Vec<_>>();
            interleave.extend_from_slice(&reverse);
            interleave.extend_from_slice(&order);
            for (a, b) in [
                (&full, &original),
                (&original, &filtered),
                (&filtered, &compact),
                (&full, &compact),
            ] {
                let transfer = lift(a, b);
                counts.projections += 1;
                for &ij in &order {
                    check_cell(a, b, &transfer, ij, answer[ij[0]] & bit(ij[1]) != 0, counts);
                }
                for requests in [&order, &reverse, &interleave] {
                    compare(a, b, &transfer, requests, counts);
                }
            }
        }
    }
}

pub fn check() -> Cases {
    let mut c = Cases::default();
    for mask in 0..512 {
        let out = [mask & 7, (mask >> 3) & 7, (mask >> 6) & 7];
        exhaustive(&out, &mut c);
    }
    assert!(c.tied_contacts > 0 && c.negative > 0 && c.late > 0 && c.free > 0);
    c
}

pub fn previous_hit() {
    // A direct hit from an earlier demand must still be visible.
    // The third request regresses but pays at most the saved round.
    let out = [bit(0) | bit(2), bit(1), 0];
    let back = transpose(&out);
    let kept = first(&out, &back, true);
    assert_eq!(kept, 0);
    let old = make(&out, &back, Mask::MAX, [0, 0]);
    let new = make(&out, &back, kept, [7, bit(1)]);
    let order = [[1, 0], [1, 1], [1, 2]];
    assert_eq!(profile(&old, &order), [(2, false), (0, true), (0, false)]);
    assert_eq!(profile(&new, &order), [(1, false), (0, true), (1, false)]);
}

pub fn distraction(h: usize) {
    let s = 2 * h + 1;
    let t = s + 1;
    let mut out = vec![0; 4 * h + 3];
    out[s] = bit(0) | bit(t);
    out[0] = bit(t);
    for i in 0..h {
        let x = i + 1;
        let y = h + i + 1;
        out[s] |= bit(x);
        out[x] = bit(t + i + 1);
        out[t + h + i + 1] = bit(y);
        out[y] = bit(t);
    }
    let back = transpose(&out);
    let u = first(&out, &back, false);
    let p = first(&out, &back, true);
    assert_eq!(u, bit(s) - 2);
    assert_eq!(p, u | bit(0));
    let visible = [bit(t), bit(s)];
    let old = make(&out, &back, Mask::MAX, [0, 0]);
    let cut = make(&out, &back, u, [Mask::MAX; 2]);
    let split = make(&out, &back, u, visible);
    let kept = make(&out, &back, p, visible);
    for (tapes, cost) in [(&old, 1), (&cut, h + 2), (&split, h + 1), (&kept, 1)] {
        assert_eq!(profile(tapes, &[[s, t]]), [(cost, true)]);
    }
    let transfer = lift(&old, &kept);
    check_cell(&old, &kept, &transfer, [s, t], true, &mut Cases::default());
}
