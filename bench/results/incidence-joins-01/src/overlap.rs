//! Coalesce matches immediately. A key can contribute to many cells only
//! when both incidence lists have multiple labels for that key.
use super::{Result, contract::Cell, ensure, incidence::Side, index::Image};
use std::{cmp::Ordering, collections::HashMap};

#[derive(Default)]
pub struct Statistics {
    pub memberships: usize,
    pub terms: usize,
    pub products: usize,
    pub cells: usize,
}

fn align(
    budget: super::Limits,
    a: &Side,
    b: &Side,
    stats: &mut Statistics,
    mut put: impl FnMut(u64, u64, u64),
) -> Result<Vec<Cell>> {
    let mut map = HashMap::<(u64, u64), u64>::new();
    let (mut i, mut j) = (0, 0);
    let limit = a.len() + b.len();
    let mut pairs = 0;
    stats.memberships += limit;
    while i < a.len() && j < b.len() {
        match a.key(i).cmp(&b.key(j)) {
            Ordering::Less => i = a.next_key(i),
            Ordering::Greater => j = b.next_key(j),
            Ordering::Equal => {
                let (m, n) = (a.next_key(i), b.next_key(j));
                // In a homogeneous orientation at least one length is one.
                // Reject unbounded label products in mixed orientations.
                ensure(
                    m - i <= (limit - pairs) / (n - j),
                    "overlap exceeds incidence budget",
                )?;
                pairs += (m - i) * (n - j);
                budget.check(stats.products + pairs)?;
                stats.terms += 1;
                for l in i..m {
                    for r in j..n {
                        let pair = (a.label(l), b.label(r));
                        *map.entry(pair).or_default() += 1;
                        put(pair.0, pair.1, a.key(i));
                    }
                }
                (i, j) = (m, n);
            }
        }
    }
    stats.products += pairs;
    stats.cells += map.len();
    let mut out: Vec<_> = map.into_iter().map(|((x, y), w)| Cell(x, y, w)).collect();
    out.sort_unstable();
    Ok(out)
}

fn collect(
    image: &Image,
    [p, q, r]: [u64; 3],
    mut put: impl FnMut(usize, u64, u64, u64),
) -> Result<([Vec<Cell>; 3], Statistics)> {
    let mut stats = Statistics::default();
    let (Some(p), Some(q), Some(r)) = (image.lookup(p), image.lookup(q), image.lookup(r)) else {
        return Ok((Default::default(), stats));
    };
    let a = align(
        image.limits,
        r.side(true),
        p.side(false),
        &mut stats,
        |i, j, t| put(0, i, j, t),
    )?;
    let b = align(
        image.limits,
        p.side(true),
        q.side(false),
        &mut stats,
        |i, j, t| put(1, i, j, t),
    )?;
    let c = align(
        image.limits,
        q.side(true),
        r.side(false),
        &mut stats,
        |i, j, t| put(2, i, j, t),
    )?;
    Ok(([a, b, c], stats))
}

pub fn factors(image: &Image, q: [u64; 3]) -> Result<([Vec<Cell>; 3], Statistics)> {
    collect(image, q, |_, _, _, _| {})
}

pub fn emit(
    image: &Image,
    q: [u64; 3],
    cap: u64,
    mut consumer: impl FnMut([u64; 3]) -> Result<()>,
) -> Result<u64> {
    let mut ids: [HashMap<(u64, u64), Vec<u64>>; 3] = Default::default();
    let (weights, _) = collect(image, q, |axis, i, j, t| {
        ids[axis].entry((i, j)).or_default().push(t)
    })?;
    // A bounded export fails before the first visible row. This extra check
    // is charged to enumeration, never to the independent counting arm.
    let expected = super::contract::count(&weights, true).0;
    ensure(expected <= cap as u128, "export exceeds row cap")?;
    let mut n = 0;
    super::contract::triangles(&weights, |a, b, c| {
        for &x in &ids[0][&(a, b)] {
            for &y in &ids[1][&(b, c)] {
                for &z in &ids[2][&(c, a)] {
                    consumer([x, y, z])?;
                    n += 1;
                }
            }
        }
        Ok(())
    })?;
    ensure(n as u128 == expected, "export differs from scalar")?;
    Ok(n)
}
