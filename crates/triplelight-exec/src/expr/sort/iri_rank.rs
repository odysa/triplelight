//! Exact ORDER BY for a full sequence of bound IRI columns. A compact code
//! represents each distinct observed ID. Its rank compares the IRI string
//! just as order_cmp does, independent of dictionary layout and spelling.
//! The original ordinal is always ascending, including for descending keys.

use crate::id_hash::IdMap;
use crate::model::id_tag;
use crate::storage::Dictionary;
use crate::{Row, storage_failure};
use triplelight_iri::Iri;
use triplelight_rdf::TermRef;

mod project;

const MAX_KEYS: usize = 8;
const BLOCK: usize = 256;
const MAX_ROWS: usize = 1 << 20;
const MAX_IRI_BYTES: usize = 4096;
const MAX_TEXT_BYTES: usize = 8 << 20;
type Entry = ([u16; MAX_KEYS], usize);

/// Only called without a LIMIT or memory budget. False leaves the input intact.
/// Tracing is for untimed diagnostics and requires a separate opt-in.
pub(super) fn try_sort(
    dict: &(impl Dictionary + ?Sized),
    rows: &mut [Row],
    desc: &[bool],
    column: impl Fn(usize) -> Option<usize>,
    check: impl Fn(),
) -> bool {
    if std::env::var("TL_IRI_RANK").as_deref() != Ok("1") {
        return false;
    }
    let Some(distinct) = sort(dict, rows, desc, column, check) else {
        return false;
    };
    if std::env::var("TL_IRI_RANK_TRACE").as_deref() == Ok("1") {
        eprintln!(
            "IRI_RANK214 rows={} keys={} distinct={distinct}",
            rows.len(),
            desc.len()
        );
    }
    true
}

fn sort(
    dict: &(impl Dictionary + ?Sized),
    rows: &mut [Row],
    desc: &[bool],
    column: impl Fn(usize) -> Option<usize>,
    check: impl Fn(),
) -> Option<usize> {
    if !(2..=MAX_ROWS).contains(&rows.len()) || !(1..=MAX_KEYS).contains(&desc.len()) {
        return None;
    }
    let mut cols = [0; MAX_KEYS];
    for (k, col) in cols[..desc.len()].iter_mut().enumerate() {
        *col = column(k)?;
    }
    check();
    let mut order: Vec<Entry> = Vec::new();
    order.try_reserve_exact(rows.len()).ok()?;
    let mut codes = IdMap::<u16>::default();
    codes.try_reserve(rows.len().min(1024)).ok()?;
    for (i, row) in rows.iter().enumerate() {
        if i.is_multiple_of(512) {
            check();
        }
        let mut key = [0; MAX_KEYS];
        for (k, &col) in cols[..desc.len()].iter().enumerate() {
            let id = *row.get(col)?;
            if id_tag::of(id) != id_tag::IRI {
                return None;
            }
            key[k] = if let Some(&code) = codes.get(&id) {
                code
            } else {
                let code = u16::try_from(codes.len()).ok()?;
                codes.try_reserve(1).ok()?;
                codes.insert(id, code);
                code
            };
        }
        order.push((key, i));
    }
    let ranks = lexical_ranks(dict, codes, false, &check)?;
    for (i, (key, _)) in order.iter_mut().enumerate() {
        if i.is_multiple_of(512) {
            check();
        }
        for (part, &descending) in key.iter_mut().zip(desc) {
            let rank = ranks[*part as usize];
            *part = if descending { !rank } else { rank };
        }
    }
    checked_sort(&mut order, &check);
    permute(rows, &mut order, &check);
    Some(ranks.len())
}

fn iri(term: TermRef<'_>, remaining: &mut usize) -> Option<String> {
    let TermRef::NamedNode(node) = term else {
        return None;
    };
    let text = node.as_str();
    if text.len() > MAX_IRI_BYTES {
        return None;
    }
    *remaining = remaining.checked_sub(text.len())?;
    Iri::validate(text).ok()?;
    let mut name = String::new();
    name.try_reserve_exact(text.len()).ok()?;
    name.push_str(text);
    Some(name)
}

/// Read sorted IDs in batches for disk locality. A callback position
/// refers to the request block, regardless of the order of delivery.
fn lexical_ranks(
    dict: &(impl Dictionary + ?Sized),
    codes: IdMap<u16>,
    reordered: bool,
    check: &impl Fn(),
) -> Option<Vec<u16>> {
    let mut ids = Vec::new();
    ids.try_reserve_exact(codes.len()).ok()?;
    ids.extend(codes.keys().copied());
    checked_sort(&mut ids, check);
    let mut names = Vec::new();
    names.try_reserve_exact(ids.len()).ok()?;
    let mut remaining = MAX_TEXT_BYTES;
    for block in ids.chunks(BLOCK) {
        check();
        let start = names.len();
        let mut seen = [false; BLOCK];
        let mut valid = true;
        dict.with_terms(block, &mut |i, term| {
            if !valid || i >= block.len() || seen[i] {
                valid = false;
                return;
            }
            seen[i] = true;
            if let Some(name) = iri(term, &mut remaining) {
                names.push((name, codes[&block[i]]));
            } else {
                valid = false;
            }
        })
        .unwrap_or_else(|e| storage_failure(e));
        if !valid || names.len() - start != block.len() {
            return None;
        }
    }
    drop(ids);
    drop(codes);
    checked_sort(&mut names, check);
    let mut ranks = Vec::new();
    ranks.try_reserve_exact(names.len()).ok()?;
    ranks.resize(names.len(), 0);
    let mut rank = 0;
    for (i, (name, code)) in names.iter().enumerate() {
        if i.is_multiple_of(512) {
            check();
        }
        // When the producer changed the witness order, equal comparison
        // keys must also have identical physical identifiers.
        if reordered && i > 0 && names[i - 1].0 == *name {
            return None;
        }
        if i > 0 && names[i - 1].0 != *name {
            // No more names than distinct u16 codes. Equal names share a rank.
            rank = i as u16;
        }
        ranks[*code as usize] = rank;
    }
    Some(ranks)
}

fn checked_sort<T: Ord>(items: &mut [T], check: &impl Fn()) {
    check();
    let mut comparisons = 0usize;
    items.sort_unstable_by(|a, b| {
        comparisons += 1;
        if comparisons.is_multiple_of(2048) {
            check();
        }
        a.cmp(b)
    });
}

/// order[dst].1 is the source row. Consume each cycle by moving the
/// displaced first row along it. No fallback is possible after this point.
fn permute(rows: &mut [Row], order: &mut [Entry], check: &impl Fn()) {
    let mut swaps = 0usize;
    for start in 0..order.len() {
        if start.is_multiple_of(1024) {
            check();
        }
        let mut dst = start;
        while order[dst].1 != dst {
            let src = std::mem::replace(&mut order[dst].1, dst);
            if src == start {
                break;
            }
            rows.swap(dst, src);
            dst = src;
            swaps += 1;
            if swaps.is_multiple_of(1024) {
                check();
            }
        }
    }
    check();
}

#[cfg(test)]
mod tests;
