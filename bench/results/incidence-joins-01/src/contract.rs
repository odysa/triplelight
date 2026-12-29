//! Exact arithmetic on weighted overlaps. The input has at most u32::MAX
//! triples, so even the product of three input cardinalities fits in u128.
use std::cmp::Ordering;
use std::collections::{HashMap, HashSet};

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Cell(pub u64, pub u64, pub u64);

#[derive(Default, Debug)]
pub struct Work {
    pub cuts: usize,
    pub removed: usize,
    pub chain_visits: usize,
    pub merge_steps: u64,
    pub residual_terms: u64,
}

fn gcd(mut a: u64, mut b: u64) -> u64 {
    while b != 0 {
        (a, b) = (b, a % b)
    }
    a
}

struct Cut {
    row: HashMap<u64, u64>,
    column: HashMap<u64, u64>,
    rest: Vec<Cell>,
}

// The nonzero support of a full row is the set of active columns.
// Normalize their componentwise minimum to a primitive integer vector.
// Every extracted term is nonnegative, even when the original support has rank above one.
fn extract(input: &[Cell]) -> Option<Cut> {
    if input.is_empty() {
        return None;
    }
    let row_eq = |x: &Cell, y: &Cell| x.0 == y.0;
    let max = input.chunk_by(row_eq).map(|v| v.len()).max()?;
    let mut active = HashSet::with_capacity(max);
    for e in input {
        active.insert(e.1);
        if active.len() > max {
            return None;
        }
    }
    drop(active);
    let mut floor = vec![u64::MAX; max];
    for row in input.chunk_by(row_eq).filter(|r| r.len() == max) {
        for (g, c) in floor.iter_mut().zip(row) {
            *g = (*g).min(c.2);
        }
    }
    let scale = floor.iter().copied().reduce(gcd)?;
    for v in &mut floor {
        *v /= scale
    }
    let mut cut = Cut {
        row: HashMap::new(),
        column: HashMap::new(),
        rest: Vec::new(),
    };
    for row in input.chunk_by(row_eq) {
        if row.len() < max {
            cut.rest.extend_from_slice(row);
            continue;
        }
        let u = row.iter().zip(&floor).map(|(c, v)| c.2 / v).min()?;
        debug_assert!(u > 0);
        if cut.column.is_empty() {
            cut.column
                .extend(row.iter().zip(&floor).map(|(cell, &val)| (cell.1, val)));
        }
        cut.row.insert(row[0].0, u);
        for (&Cell(x, y, w), &v) in row.iter().zip(&floor) {
            let remaining = w - u * v;
            if remaining != 0 {
                cut.rest.push(Cell(x, y, remaining))
            }
        }
    }
    Some(cut)
}

fn path(a: &Cut, b: &[Cell], c: &[Cell], work: &mut Work) -> u128 {
    let mut partial = HashMap::<u64, u128>::new();
    work.chain_visits += b.len() + c.len();
    for &Cell(y, z, w) in b {
        if let Some(&v) = a.column.get(&y) {
            *partial.entry(z).or_default() += w as u128 * v as u128;
        }
    }
    let mut count = 0;
    for &Cell(z, x, w) in c {
        if let (Some(&v), Some(&u)) = (partial.get(&z), a.row.get(&x)) {
            count += v * w as u128 * u as u128;
        }
    }
    count
}

fn runs(input: &[Cell]) -> HashMap<u64, &[Cell]> {
    input
        .chunk_by(|a, b| a.0 == b.0)
        .map(|part| (part[0].0, part))
        .collect()
}

fn meet(
    mut b: &[Cell],
    mut c: &[Cell],
    work: &mut Work,
    mut found: impl FnMut(u64) -> super::Result<()>,
) -> super::Result<u128> {
    let mut sum = 0;
    while let (Some(y), Some(z)) = (b.first(), c.first()) {
        work.merge_steps += 1;
        match y.1.cmp(&z.1) {
            Ordering::Less => {
                let n = if b.len() > 8 * c.len() {
                    b.partition_point(|e| e.1 < z.1)
                } else {
                    1
                };
                b = &b[n..];
            }
            Ordering::Greater => {
                let n = if c.len() > 8 * b.len() {
                    c.partition_point(|e| e.1 < y.1)
                } else {
                    1
                };
                c = &c[n..];
            }
            Ordering::Equal => {
                sum += y.2 as u128 * z.2 as u128;
                found(y.1)?;
                work.residual_terms += 1;
                b = &b[1..];
                c = &c[1..];
            }
        }
    }
    Ok(sum)
}

// Visit the smallest edge set. Intersect neighbor lists directly,
// without allocating the two-edge path relation.
fn close(
    a: &[Cell],
    b: &[Cell],
    c: &[Cell],
    work: &mut Work,
    mut found: impl FnMut(u64, u64, u64) -> super::Result<()>,
) -> super::Result<u128> {
    if a.is_empty() || b.is_empty() || c.is_empty() {
        return Ok(0);
    }
    let mut reverse: Vec<_> = c.iter().map(|e| Cell(e.1, e.0, e.2)).collect();
    reverse.sort_unstable();
    let next = runs(b);
    let prev = runs(&reverse);
    let mut sum = 0;
    for &Cell(x, y, w) in a {
        if let (Some(r), Some(s)) = (next.get(&y), prev.get(&x)) {
            sum += w as u128 * meet(r, s, work, |z| found(x, y, z))?;
        }
    }
    Ok(sum)
}

fn extract_either(input: &[Cell], both: bool) -> Option<Cut> {
    if let Some(cut) = extract(input) {
        return Some(cut);
    }
    if !both || input.is_empty() {
        return None;
    }
    // Reverse the factorization locally. The variables of the graph
    // pattern and the direction of the cycle stay fixed.
    let mut swapped: Vec<_> = input.iter().map(|e| Cell(e.1, e.0, e.2)).collect();
    swapped.sort_unstable();
    let Cut {
        row,
        column,
        mut rest,
    } = extract(&swapped)?;
    for e in &mut rest {
        std::mem::swap(&mut e.0, &mut e.1)
    }
    rest.sort_unstable();
    Some(Cut {
        row: column,
        column: row,
        rest,
    })
}

// Multilinearity partitions contributions by the first extracted term.
// Later cuts see earlier residuals. The final term uses only residuals.
pub fn count(input: &[Vec<Cell>; 3], peel: bool) -> (u128, Work) {
    run(input, peel, false)
}

pub fn run(input: &[Vec<Cell>; 3], peel: bool, both: bool) -> (u128, Work) {
    use std::borrow::Cow;
    let mut parts: [Cow<'_, [Cell]>; 3] =
        std::array::from_fn(|i| Cow::Borrowed(input[i].as_slice()));
    let mut answer = 0;
    let mut work = Work::default();
    if peel {
        for i in 0..3 {
            if parts.iter().any(|m| m.is_empty()) {
                return (answer, work);
            }
            if let Some(cut) = extract_either(&parts[i], both) {
                work.cuts += 1;
                work.removed += parts[i].len() - cut.rest.len();
                answer += path(&cut, &parts[(i + 1) % 3], &parts[(i + 2) % 3], &mut work);
                parts[i] = Cow::Owned(cut.rest);
            }
        }
    }
    let i = (0..3).min_by_key(|&i| parts[i].len()).unwrap();
    answer += close(
        &parts[i],
        &parts[(i + 1) % 3],
        &parts[(i + 2) % 3],
        &mut work,
        |_, _, _| Ok(()),
    )
    .expect("infallible count");
    (answer, work)
}

pub fn triangles(
    input: &[Vec<Cell>; 3],
    mut found: impl FnMut(u64, u64, u64) -> super::Result<()>,
) -> super::Result<()> {
    let i = (0..3).min_by_key(|&i| input[i].len()).unwrap();
    close(
        &input[i],
        &input[(i + 1) % 3],
        &input[(i + 2) % 3],
        &mut Work::default(),
        |x, y, z| match i {
            0 => found(x, y, z),
            1 => found(z, x, y),
            _ => found(y, z, x),
        },
    )?;
    Ok(())
}
