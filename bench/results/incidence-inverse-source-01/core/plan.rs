//! Build and recheck a lane. The driver has already checked bijectivity.
use crate::{
    buckets::{Choices, NONE, WIDTH, assign},
    index::{Access, Raw, T, encode, limit, size},
};

fn each(raw: &Raw<'_>, rotation: &[usize], mut visit: impl FnMut(&[usize])) {
    let mut seen = vec![false; raw.len()];
    let mut cycle = Vec::new();
    for start in 0..raw.len() {
        if seen[start] {
            continue;
        }
        cycle.clear();
        let mut x = start;
        while !seen[x] {
            seen[x] = true;
            cycle.push(x);
            let y = raw.get(x);
            x = if rotation.is_empty() { y } else { rotation[y] };
        }
        assert_eq!(x, start);
        visit(&cycle);
    }
}

pub(crate) fn build(raw: &Raw<'_>, adaptive: bool) -> Vec<u64> {
    let n = raw.len();
    if n <= T {
        return vec![];
    }
    let mut choices: Vec<Choices> = vec![];
    let mut costs = [0usize; T + 1];
    each(raw, &[], |cy| {
        if cy.len() > T {
            choices.push(cy[..WIDTH].try_into().unwrap());
        }
        if adaptive {
            for (t, entries) in costs.iter_mut().enumerate().take(cy.len()).skip(1) {
                *entries += cy.len().div_ceil(t);
            }
        }
    });
    if adaptive {
        for (t, &m) in costs.iter().enumerate().skip(1) {
            if m <= 65535 && size(n, m, false) <= limit(n) {
                return assemble(raw, t, &[], |_| {});
            }
        }
    }
    let pivots = if choices.len() > 1 {
        assign(&choices, n)
    } else {
        vec![]
    };
    assemble(raw, T, &pivots, |_| {})
}

pub(crate) fn assemble(
    raw: &Raw<'_>,
    t: usize,
    picks: &[usize],
    mut segment: impl FnMut(&[usize]),
) -> Vec<u64> {
    let n = raw.len();
    let mut rotate = vec![];
    if !picks.is_empty() {
        assert_eq!(t, T);
        rotate = (0..n).collect();
        let mut keys = picks.to_vec();
        keys.sort_unstable();
        let mut prev = *keys.last().unwrap();
        for &v in &keys {
            assert_ne!(prev / WIDTH, v / WIDTH);
            rotate[prev] = v;
            prev = v;
        }
        each(raw, &[], |cy| {
            let c = cy.iter().filter(|&&x| rotate[x] != x).count();
            assert_eq!(c, usize::from(cy.len() > T), "pivot multiplicity");
        });
    }
    let mut back = vec![NONE; n];
    each(raw, &rotate, |cy| {
        if cy.len() <= t {
            segment(cy);
        } else {
            for (i, part) in cy.chunks(t).enumerate() {
                segment(part);
                let end = if (i + 1) * t >= cy.len() {
                    0
                } else {
                    (i + 1) * t
                };
                back[cy[end]] = part[0];
            }
        }
    });
    let out = encode(&back, t, picks);
    assert!(out.len() <= limit(n));
    out
}

// A complete analytic count over every possible target. The position of a
// bit field may straddle a file page even when lane boundaries align to words.
#[derive(Default)]
pub(crate) struct Count {
    pub(crate) groups: usize,
    pub(crate) worst: usize,
    pub(crate) fields: u64,
    pub(crate) trusted: u64,
    pub(crate) pages4: u64,
    pub(crate) pages16: u64,
    pub(crate) max4: usize,
    pub(crate) max16: usize,
}

fn pages(slots: &[usize], off: usize, b: usize, page: usize) -> usize {
    let mut set = [0u64; 5];
    let mut seen = 0;
    let mut add = |which: usize| {
        let word = &mut set[which / 64];
        let mask = 1u64 << (which % 64);
        seen += usize::from(*word & mask == 0);
        *word |= mask;
    };
    let start = (off % page) * 8;
    for &i in slots {
        let p = (start + i * b) / (page * 8);
        let q = (start + (i + 1) * b - 1) / (page * 8);
        add(p);
        if p != q {
            add(q);
        }
    }
    seen
}

pub(crate) fn recheck(raw: &Raw<'_>, bytes: &[u64], a: &Access<'_>, off: usize, b: usize) -> Count {
    let mut count = Count::default();
    let pivots = a.pivots();
    if !pivots.is_empty() {
        let mut map: Vec<usize> = (0..raw.len()).collect();
        let mut prev = *pivots.last().unwrap();
        for &x in &pivots {
            map[prev] = x;
            prev = x;
        }
        for (i, &x) in map.iter().enumerate() {
            assert_eq!(a.rotate(i), x);
        }
    }
    let canonical = assemble(raw, a.step(), &pivots, |slots| {
        let d = slots.len();
        let p = pages(slots, off, b, 4096);
        let q = pages(slots, off, b, 16384);
        count.groups += 1;
        count.worst = count.worst.max(d);
        count.fields += (d * d) as u64;
        count.trusted += (d * d.min(a.step() - 1)) as u64;
        count.pages4 += (p * d) as u64;
        count.pages16 += (q * d) as u64;
        count.max4 = count.max4.max(p);
        count.max16 = count.max16.max(q);
    });
    assert!(bytes == canonical.as_slice(), "noncanonical lane");
    count
}
