//! RDF ID operations for the common benchmark. The index chooses the physical
//! path for each ordered range. All joins preserve multiplicity of witnesses.
use crate::contract::{Index, Order, Triple, Work, ORDERS};

pub type Pattern = [Option<u64>; 3];
pub type Posting = (Order, [u64; 2]);

pub fn scan<T: Index>(
    index: &T,
    pattern: Pattern,
    work: &mut Work,
    emit: &mut dyn FnMut(Triple) -> bool,
) {
    let (order, n) = ORDERS
        .into_iter()
        .map(|order| {
            let n = order.iter().take_while(|&&j| pattern[j].is_some()).count();
            (order, n)
        })
        .max_by_key(|&(_, n)| n)
        .unwrap();
    let fixed = order.map(|i| pattern[i].unwrap_or_default());
    index.visit(order, &fixed[..n], 0, None, work, emit);
}

pub fn contains<T: Index>(index: &T, row: Triple, work: &mut Work) -> bool {
    index.seek(ORDERS[0], &row, 0, work).is_some()
}

pub fn forward(subject: u64, predicate: u64) -> Posting {
    ([0, 1, 2], [subject, predicate])
}
pub fn reverse(object: u64, predicate: u64) -> Posting {
    ([2, 1, 0], [object, predicate])
}
pub fn predicates(subject: u64, object: u64) -> Posting {
    ([0, 2, 1], [subject, object])
}

pub fn neighbors<T: Index>(
    index: &T,
    posting: Posting,
    work: &mut Work,
    emit: &mut dyn FnMut(u64) -> bool,
) {
    let (order, head) = posting;
    index.visit(order, &head, 0, None, work, &mut |row| emit(row[order[2]]));
}

/// For a fixed subject s, enumerate (x,y) with s-p->x, x-q->y, s-r->y.
/// Projection to y may return y multiple times. Neither x nor y is DISTINCT.
pub fn triangles<T: Index>(
    index: &T,
    s: u64,
    [p, q, r]: Triple,
    work: &mut Work,
    emit: &mut dyn FnMut(u64, u64) -> bool,
) {
    let roots = bindings(index, forward(s, p), work);
    for x in roots {
        let mut more = true;
        index.intersect(forward(x, q), forward(s, r), work, &mut |y| {
            more = emit(x, y);
            more
        });
        if !more {
            break;
        }
    }
}

fn bindings<T: Index>(index: &T, posting: Posting, work: &mut Work) -> Vec<u64> {
    let mut ids = Vec::new();
    neighbors(index, posting, work, &mut |v| {
        ids.push(v);
        true
    });
    work.buffered += ids.len() as u64;
    ids
}

/// COUNT(*) for the same join. Native direct counting can avoid result IDs.
pub fn aggregate<T: Index>(index: &T, s: u64, [p, q, r]: Triple, work: &mut Work) -> u128 {
    bindings(index, forward(s, p), work)
        .into_iter()
        .map(|x| u128::from(index.intersect_count(forward(x, q), forward(s, r), work)))
        .sum()
}
