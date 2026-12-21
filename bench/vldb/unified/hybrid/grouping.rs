//! Derive two exact partitions in either order using one bit per input row.
//! Even after discarding duplicate S lists, the surviving S representatives
//! distinguish exactly the same O lists. For each missing S, its representative
//! supplies every p and o. The reverse construction is symmetric.
use super::{Directory, Fibers, Gap, Relation, Triple, Walk};
use std::ops::Range;
mod refine;

#[derive(Clone, Copy)]
enum Build {
    Independent,
    Subjects,
    Objects,
    Refine,
    Sparse,
    Bands,
    Ranked,
}

pub(super) fn build<const J: bool>(sorted: &[Triple]) -> Option<Fibers<J>> {
    // A joint class requires both signatures on the original terms.
    // Terminals have a different removal map inside the core.
    if J || u32::try_from(sorted.len()).is_err() || std::env::var_os("TL_SUCCINCT_LEAVES").is_some()
    {
        return None;
    }
    let mode = match std::env::var("TL_FIBER_BUILD").as_deref() {
        Ok("independent") => Build::Independent,
        Ok("subjects") => Build::Subjects,
        Ok("objects") => Build::Objects,
        Ok("refine") => Build::Refine,
        Ok("sparse") => Build::Sparse,
        Ok("bands") => Build::Bands,
        Ok("ranked") => Build::Ranked,
        _ => return None,
    };
    Some(assemble(sorted, mode))
}

fn assemble<const J: bool>(input: &[Triple], mode: Build) -> Fibers<J> {
    assert!(!J);
    let mut removed = vec![0u64; input.len().div_ceil(64)];
    let rows = input.chunk_by(|a, b| a == b).count();
    let first = if matches!(mode, Build::Objects) { 2 } else { 0 };
    let first_map = partition(input, first, &mut removed, false, rows);
    let filter = !matches!(mode, Build::Independent);
    let count = if filter {
        rows - removed
            .iter()
            .map(|bits| bits.count_ones() as usize)
            .sum::<usize>()
    } else {
        rows
    };
    let second_map = match mode {
        Build::Refine | Build::Sparse | Build::Bands | Build::Ranked => {
            refine::objects(input, &mut removed, mode)
        }
        _ => partition(input, 2 - first, &mut removed, filter, count),
    };
    let (subjects, objects) = if first == 0 {
        (first_map, second_map)
    } else {
        (second_map, first_map)
    };
    Fibers {
        gap: Gap::current(),
        walk: Walk::current(),
        core: Relation::selected(input, &removed),
        subjects,
        objects: Some(objects),
        rows: rows as u64,
    }
}

/// All positions refer to immutable original rows. For S they already
/// sort by (p,o). For O, stable SPO position within an O sorts by (s,p).
/// Either order is canonical for equality of a tagged neighborhood.
fn partition(
    input: &[Triple],
    axis: usize,
    removed: &mut [u64],
    filter: bool,
    count: usize,
) -> Directory {
    let mut order = Vec::with_capacity(count);
    for (i, row) in input.iter().enumerate() {
        if (i == 0 || row != &input[i - 1]) && (!filter || removed[i / 64] >> (i % 64) & 1 == 0) {
            order.push(i as u32);
        }
    }
    assert_eq!(order.len(), count);
    let term = |&rank: &u32| input[rank as usize][axis];
    if axis == 2 {
        order.sort_unstable_by_key(|rank| (term(rank), *rank));
    }
    let mut spans = Vec::new();
    let mut begin = 0;
    for group in order.chunk_by(|a, b| term(a) == term(b)) {
        let end = begin + group.len() as u32;
        spans.push(begin..end);
        begin = end;
    }
    let list = |r: &Range<u32>| &order[r.start as usize..r.end as usize];
    let id = |r: &Range<u32>| term(&order[r.start as usize]);
    let signatures = |r: &Range<u32>| {
        list(r).iter().map(|&i| {
            let row = input[i as usize];
            (row[1], row[2 - axis])
        })
    };
    spans.sort_unstable_by(|a, b| {
        a.len()
            .cmp(&b.len())
            .then_with(|| signatures(a).cmp(signatures(b)))
            .then_with(|| id(a).cmp(&id(b)))
    });
    let mut aliases = Vec::new();
    for family in spans.chunk_by(|a, b| a.len() == b.len() && signatures(a).eq(signatures(b))) {
        let owner = id(&family[0]);
        for member in &family[1..] {
            aliases.push((id(member), owner));
            for &i in list(member) {
                let i = i as usize;
                removed[i / 64] |= 1 << (i % 64);
            }
        }
    }
    drop(spans);
    drop(order);
    aliases.sort_unstable();
    Directory::build(&aliases)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::contract::Index;

    fn same(rows: &mut [Triple]) {
        rows.sort_unstable();
        let mut reference = Vec::new();
        Fibers::<false>::build(rows).write(&mut reference).unwrap();
        for policy in [
            Build::Independent,
            Build::Subjects,
            Build::Objects,
            Build::Refine,
            Build::Sparse,
            Build::Bands,
            Build::Ranked,
        ] {
            let mut test = Vec::new();
            assemble::<false>(rows, policy).write(&mut test).unwrap();
            assert_eq!(test, reference);
        }
    }

    #[test]
    fn representatives_are_complete_for_the_opposite_role() {
        for mask in 0..512 {
            let mut rows = Vec::new();
            let ids = [0, 19, u64::MAX];
            for i in 0..3 {
                for j in 0..3 {
                    if mask & (1 << (i * 3 + j)) != 0 {
                        let t = [ids[i], 0, ids[j]];
                        rows.extend([t, t]);
                    }
                    if mask & (1 << (j * 3 + i)) != 0 && i == 1 {
                        rows.push([ids[j], u64::MAX, ids[i]]);
                    }
                }
            }
            same(&mut rows);
        }
    }

    #[test]
    fn fragments_of_unequal_size_cannot_merge_at_machine_word_boundaries() {
        let mut rows = Vec::new();
        for s in 0..129 {
            for o in 0..71 {
                if (s + o) % 5 == 2 || (o == 64 && s >= 65) {
                    rows.push([s * 7, 0, o * 19]);
                    if o % 13 == 2 {
                        rows.push([s * 7, 0, o * 19]);
                    }
                }
            }
        }
        same(&mut rows);
    }
}
