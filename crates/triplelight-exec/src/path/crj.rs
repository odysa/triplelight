//! Opt-in observation of the actual pair batches reaching eval_path.
//! Earlier anchored and producer shortcuts remain outside this census.
use super::{Ctx, Endpoint, P, Row, Snapshot, TermId, UNBOUND, Walk};
use crate::MemoryBudget;
use std::{fs::OpenOptions, io::Write, path::PathBuf, sync::OnceLock};

fn log() -> Option<&'static PathBuf> {
    static LOG: OnceLock<Option<PathBuf>> = OnceLock::new();
    LOG.get_or_init(|| {
        if std::env::var("TL_CRJ").as_deref() != Ok("observe") { return None }
        std::env::var_os("TL_CRJ_LOG").map(PathBuf::from)
    }).as_ref()
}

#[derive(Default)]
struct Counts {
    sources: usize,
    targets: usize,
    pairs: usize,
}

fn record(rows: usize, reason: &str, walk: Option<&Walk>, counts: Counts) {
    let Some(path) = log() else { return };
    let eligible = matches!(reason, "eligible" | "observe_capacity");
    let plus = walk.is_some_and(|w| !w.zero);
    let inverse = walk.is_some_and(|w| w.reverse);
    let known = walk.is_some_and(|w| w.predicate.is_some());
    let Counts { sources, targets, pairs } = counts;
    let line = format!(
        "{{\"v\":1,\"strategy\":\"observe\",\"eligible\":{eligible},\"reason\":\"{reason}\",\"rows\":{rows},\
         \"sources\":{sources},\"targets\":{targets},\"pairs\":{pairs},\"plus\":{plus},\"inverse\":{inverse},\
         \"predicate_known\":{known},\"events\":0,\"seeks\":0,\"edges\":0,\"rounds\":0,\"scheduler_ns\":0,\"fallback\":false}}\n"
    );
    if let Err(e) = OpenOptions::new().create(true).append(true).open(path)
        .and_then(|mut f| f.write_all(line.as_bytes()))
    {
        eprintln!("TL_CRJ_LOG write failed: {e}");
    }
}

pub(super) fn skipped(rows: usize, reason: &str) {
    if log().is_some() { record(rows, reason, None, Counts::default()) }
}

fn columns(
    s: Endpoint, o: Endpoint, walk: Option<&Walk>, rows: &[Row], check: impl Fn(),
) -> Result<(usize, usize), &'static str> {
    let (Endpoint::Column(a), Endpoint::Column(b)) = (s, o) else { return Err("fixed") };
    if a == b { return Err("same") }
    if walk.is_none_or(|w| w.once) { return Err("unsupported") }
    for (i, row) in rows.iter().enumerate() {
        if i.is_multiple_of(4096) { check() }
        if row[a] == UNBOUND || row[b] == UNBOUND { return Err("unbound") }
    }
    Ok((a, b))
}

/// Sort only row indices. Even for duplicate-heavy input this uses four
/// extra bytes per binding. No mutable reference to an input row is held.
fn count(
    rows: &[Row], (a, b): (usize, usize), input: u64, budget: Option<&MemoryBudget>, check: impl Fn(),
) -> Option<Counts> {
    let n = u32::try_from(rows.len()).ok()?;
    let charge = input.checked_add(4 * u64::from(n))?;
    let _held = match budget { Some(b) => Some(b.try_charge(charge).ok()?), None => None };
    let mut order = Vec::new();
    order.try_reserve_exact(n as usize).ok()?;
    for i in 0..n {
        if i.is_multiple_of(4096) { check() }
        order.push(i);
    }
    let mut calls = 0usize;
    let mut poll = || {
        if calls.is_multiple_of(4096) { check() }
        calls += 1;
    };
    let key = |i: u32| {
        let r = &rows[i as usize];
        (r[a], r[b])
    };
    order.sort_unstable_by_key(|&i| { poll(); key(i) });
    let mut counts = Counts::default();
    let mut previous = (UNBOUND, UNBOUND);
    for &i in &order {
        poll();
        let pair = key(i);
        counts.sources += usize::from(pair.0 != previous.0);
        counts.pairs += usize::from(pair != previous);
        previous = pair;
    }
    order.sort_unstable_by_key(|&i| { poll(); key(i).1 });
    let mut last = UNBOUND;
    for &i in &order {
        poll();
        let y = key(i).1;
        counts.targets += usize::from(y != last);
        last = y;
    }
    Some(counts)
}

pub(super) fn observe<S: Snapshot + ?Sized>(
    ctx: &Ctx<'_, S>, s: Endpoint, p: &P, o: Endpoint, rows: &Vec<Row>,
) {
    if log().is_none() { return }
    let walk = Walk::from_path(p, false);
    let slots = match columns(s, o, walk.as_ref(), rows, || ctx.check()) {
        Ok(slots) => slots,
        Err(reason) => return record(rows.len(), reason, walk.as_ref(), Counts::default()),
    };
    let mut input = (rows.capacity() as u64).saturating_mul(size_of::<Row>() as u64);
    for (i, row) in rows.iter().enumerate() {
        if i.is_multiple_of(4096) { ctx.check() }
        input = input.saturating_add((row.capacity() * size_of::<TermId>()) as u64);
    }
    let counts = count(rows, slots, input, ctx.budget, || ctx.check());
    let reason = if counts.is_some() { "eligible" } else { "observe_capacity" };
    record(rows.len(), reason, walk.as_ref(), counts.unwrap_or_default());
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn actual_columns_and_bag_cardinalities_do_not_depend_on_order() {
        let mut rows: Vec<Row> = [[3, 1], [4, 2], [3, 1], [2, 1], [4, 1]].map(|v| v.map(TermId).to_vec()).into();
        let path = P::Rev(Box::new(P::Plus(Box::new(P::Link(None)))));
        let walk = Walk::from_path(&path, false);
        let classify = |input: &[Row]| columns(Endpoint::Column(0), Endpoint::Column(1), walk.as_ref(), input, || {});
        let slots = classify(&rows).unwrap();
        let budget = MemoryBudget::new(220);
        let c = count(&rows, slots, 200, Some(&budget), || {}).unwrap();
        assert_eq!((c.sources, c.targets, c.pairs), (3, 2, 4));
        assert_eq!(rows[0], rows[2]);
        assert!(count(&rows, slots, 201, Some(&budget), || {}).is_none());
        assert_eq!(budget.used(), 0);
        rows.last_mut().unwrap()[1] = UNBOUND;
        assert_eq!(classify(&rows), Err("unbound"));
        assert_eq!(columns(Endpoint::Column(0), Endpoint::Column(0), walk.as_ref(), &rows, || {}), Err("same"));
        assert_eq!(columns(Endpoint::Column(0), Endpoint::Term(TermId(9)), walk.as_ref(), &rows, || {}), Err("fixed"));
        assert_eq!(columns(Endpoint::Column(0), Endpoint::Column(1), None, &rows, || {}), Err("unsupported"));
    }
}
