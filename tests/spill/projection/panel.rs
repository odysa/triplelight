//! Independent fixture input and choice grid from scope-plan.tsv.
//! A complete receipt includes failures and cleanup status as well as
//! successful typed-bag and exact output sequence checks.
use super::{Fixture, ORDERS, Scratch, ordered};
use std::fs;
use triplelight::exec::{MemoryBudget, QueryErrorKind};

const PANEL: &str = include_str!("../../../bench/results/runtime-accounting/stream/scope-plan.tsv");

fn fixture(spec: &str) -> Fixture {
    let intervals: Vec<_> = spec
        .split(',')
        .map(|range| {
            let (lo, hi) = range.split_once("..").unwrap();
            (lo.parse().unwrap(), hi.parse().unwrap())
        })
        .collect();
    Fixture::new(&intervals)
}

fn arm(dir: &Scratch, kernel: &str, quota: u64) -> MemoryBudget {
    let b = MemoryBudget::new(quota).with_accounting();
    if matches!(kernel, "memory" | "closed") {
        return b;
    }
    if kernel == "broken" {
        let file = dir.0.join("file");
        fs::write(&file, b"not a directory").unwrap();
        return b
            .with_scratch_dir(file)
            .with_spill_rows(0)
            .with_streaming_join_scratch(true, true);
    }
    let b = b.with_scratch_dir(&dir.0);
    if matches!(kernel, "auto" | "small") {
        return b.with_streaming_join_scratch(true, true);
    }
    let b = b.with_spill_rows(0);
    match kernel {
        "legacy" => b,
        "stream" => b.with_streaming_join_scratch(true, true),
        "packed" => b
            .with_streaming_join_scratch(true, true)
            .with_inline_packed_spills()
            .with_packed_join_index()
            .with_staged_spill_growth(),
        _ => panic!("unknown join policy"),
    }
}

fn status(answer: &Result<Vec<u32>, QueryErrorKind>) -> &'static str {
    use QueryErrorKind::*;
    match answer {
        Ok(_) => "ok",
        Err(ResourceLimit) => "memory_limit",
        Err(Storage) => "storage_error",
        Err(Syntax) => "syntax",
        Err(Unsupported) => "unsupported",
        Err(Cancelled) => "cancelled",
        Err(Timeout) => "timeout",
        Err(GraphState) => "graph_error",
    }
}

fn measure() {
    let mut current = None;
    let mut store = None;
    let mut reference = None;
    let mut wrong = 0;
    let mut attempts = 0;
    for (index, request) in PANEL.lines().skip(1).enumerate() {
        let fields: Vec<_> = request.split('\t').collect();
        let [_, spec, kernel, delivery, policy, quota, expected] = fields[..] else {
            panic!("malformed ticket")
        };
        if current != Some(spec) {
            store = Some(fixture(spec));
            current = Some(spec);
        }
        let f = store.as_ref().unwrap();
        let scratch = Scratch::new("scope-panel");
        let (order, _) = ORDERS
            .into_iter()
            .find(|(_, name)| *name == policy)
            .unwrap();
        let plan = ordered(arm(&scratch, kernel, quota.parse().unwrap()), order);
        let result = f.run(&plan, delivery == "ids");
        let code = status(&result);
        if order.is_none() {
            reference = Some(result.clone());
        }
        let seq = u64::from(reference.as_ref() == Some(&result));
        let (rows, exact) = match result {
            Err(_) => (0, 0),
            Ok(mut subjects) => {
                subjects.sort_unstable();
                (subjects.len(), u64::from(subjects == f.expected))
            }
        };
        let r = plan.report().unwrap();
        let dirty = u64::from(scratch.entries() != usize::from(kernel == "broken"));
        let values = [
            r.projection_counts,
            r.projection_joins,
            r.peak_projection_held_rows,
            r.peak_projection_held_bytes,
            r.peak_projection_input_rows,
            r.peak_projection_input_bytes,
            r.peak_projection_pair_bytes,
            r.materialized_rows,
            r.materialized_bytes,
            r.admitted_bytes,
            r.peak_reserved_bytes,
            r.reserved_bytes,
            r.unwound_bytes,
            r.refusals,
            r.refused_bytes,
            r.spill_bytes,
            r.peak_spill_bytes,
            r.aborted_spill_bytes,
            r.live_spill_bytes,
            r.cleanup_failures,
            u64::from(r.saturated),
            dirty,
        ];
        let raw = values.map(|n| n.to_string()).join(" ");
        eprintln!("scope-check {index} {code} {rows} {exact} {seq} {raw}");
        attempts += 1;
        wrong += usize::from(
            code != expected
                || (code == "ok" && exact == 0)
                || seq == 0
                || r.reserved_bytes != 0
                || r.live_spill_bytes != 0
                || r.cleanup_failures != 0
                || r.saturated
                || dirty != 0,
        );
    }
    assert_eq!(attempts, 512);
    assert_eq!(wrong, 0);
}

#[test]
#[ignore = "explicit 512-query projection-order receipt on synthetic data"]
fn registered_projection_panel() {
    std::thread::Builder::new()
        .stack_size(8 << 20)
        .spawn(measure)
        .unwrap()
        .join()
        .unwrap();
}
