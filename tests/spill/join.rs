//! SPARQL controls for the opt-in partitioned streaming join.
//! All fixture rows are inline, with exact RDF terms and multiplicities.
use super::Scratch;
use std::fs;
use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, QueryResult, query_with};
use triplelight::storage::MemorySnapshot;

pub(super) fn query(left: &str, right: &str) -> String {
    format!(
        "SELECT ?k ?v WHERE {{ VALUES (?k ?v) {{ {left} }} \
             {{ SELECT ?k ?v WHERE {{ VALUES (?k ?v) {{ {right} }} }} }} }}"
    )
}

pub(super) fn answers(
    snapshot: &MemorySnapshot,
    query: &str,
    budget: &MemoryBudget,
    raw_ids: bool,
) -> Result<Vec<Vec<String>>, QueryErrorKind> {
    let options = Options {
        memory_budget: Some(budget),
        raw_ids,
        ..Options::default()
    };
    let result = query_with(snapshot, query, &options).map_err(|e| e.kind)?;
    let owned = match result {
        QueryResult::Ids(ids) => ids.decode(snapshot),
        rows => rows,
    };
    let QueryResult::Solutions { vars, rows } = owned else {
        panic!("expected SELECT rows")
    };
    assert_eq!(vars[0].as_str(), "k");
    assert_eq!(vars[1].as_str(), "v");
    Ok(rows
        .into_iter()
        .map(|r| r.into_iter().map(|v| v.unwrap().to_string()).collect())
        .collect())
}

fn receipt(case: &str, budget: &MemoryBudget, stream: bool, ids: bool, status: &str) {
    let r = budget.report().unwrap();
    assert_eq!(r.reserved_bytes, 0);
    assert_eq!(r.live_spill_bytes, 0);
    assert_eq!(r.cleanup_failures, 0);
    assert!(r.peak_reserved_bytes <= budget.limit());
    assert!(!r.saturated);
    assert_eq!(
        fs::read_dir(budget.scratch_dir().unwrap()).unwrap().count(),
        0
    );
    eprintln!(
        "spill-check {case} {stream} {ids} {status} {} {} {} {} {} {} {} {}",
        budget.limit(),
        r.peak_reserved_bytes,
        r.spill_bytes,
        r.aborted_spill_bytes,
        r.refusals,
        r.refused_bytes,
        r.unwound_bytes,
        r.materialized_rows
    );
}

#[test]
fn a_single_skewed_partition_can_drop_either_side_while_retaining_exact_bags() {
    let scratch = Scratch::new("skew");
    let snapshot = MemorySnapshot::from_ntriples(std::io::empty()).unwrap();
    let many = "(<urn:k> <urn:other>) ".repeat(4096) + "(<urn:k> UNDEF)";
    let few = r#"(<urn:k> "small"@en) (<urn:k> <urn:value>) (<urn:k> "small"@en)"#;
    let expected = [r#""small"@en"#, "<urn:value>", r#""small"@en"#].map(|x| ["<urn:k>", x]);
    for (name, q) in [("left", query(&many, few)), ("right", query(few, &many))] {
        for stream in [false, true] {
            for ids in [false, true] {
                let mut budget = MemoryBudget::new(168 << 10)
                    .with_scratch_dir(&scratch.0)
                    .with_accounting();
                // Three right rows fit. Force a spill on that side only.
                if name == "left" {
                    budget = budget.with_spill_rows(1)
                }
                if stream {
                    budget = budget.with_streaming_join_spill()
                }
                let rows = answers(&snapshot, &q, &budget, ids);
                receipt(
                    name,
                    &budget,
                    stream,
                    ids,
                    if rows.is_ok() { "ok" } else { "limit" },
                );
                assert_eq!(budget.report().unwrap().spill_bytes, 4100 * 24);
                if stream {
                    assert_eq!(rows.unwrap(), expected);
                    assert_eq!(budget.report().unwrap().aborted_spill_bytes, 0);
                } else {
                    assert_eq!(rows.unwrap_err(), QueryErrorKind::ResourceLimit);
                    assert_eq!(budget.report().unwrap().aborted_spill_bytes, 4100 * 24);
                }
            }
        }
    }
}

#[test]
fn a_real_spill_error_is_preserved_and_the_same_worker_recovers() {
    let scratch = Scratch::new("io");
    let file = scratch.0.join("file");
    fs::write(&file, b"").unwrap();
    let snapshot = MemorySnapshot::from_ntriples(std::io::empty()).unwrap();
    let left = "(<urn:k> UNDEF) ".repeat(9);
    let right = "(<urn:k> <urn:value>) ".repeat(8);
    let budget = MemoryBudget::new(1 << 20)
        .with_scratch_dir(&file)
        .with_streaming_join_spill()
        .with_spill_rows(1)
        .with_accounting();
    let rows = answers(&snapshot, &query(&left, &right), &budget, false);
    assert_eq!(rows.unwrap_err(), QueryErrorKind::Storage);
    assert_eq!(budget.report().unwrap().spill_bytes, 0);
    assert_eq!(budget.used(), 0);
    fs::remove_file(&file).unwrap();
    fs::create_dir(&file).unwrap();
    receipt("io", &budget, true, false, "storage");
    let rows = answers(&snapshot, &query(&left, &right), &budget, false).unwrap();
    assert_eq!(rows, vec![["<urn:k>", "<urn:value>"]; 72]);
    receipt("retry", &budget, true, false, "ok");
}

#[test]
fn dense_results_remain_subject_to_the_byte_cap() {
    let scratch = Scratch::new("dense");
    let snapshot = MemorySnapshot::from_ntriples(std::io::empty()).unwrap();
    let q = query(
        &"(<urn:k> UNDEF) ".repeat(48),
        &"(<urn:k> <urn:value>) ".repeat(48),
    );
    for limit in [64, 128, 512] {
        for stream in [false, true] {
            let mut budget = MemoryBudget::new(limit << 10)
                .with_scratch_dir(&scratch.0)
                .with_spill_rows(1)
                .with_accounting();
            if stream {
                budget = budget.with_streaming_join_spill()
            }
            let rows = answers(&snapshot, &q, &budget, false);
            receipt(
                "dense",
                &budget,
                stream,
                false,
                if rows.is_ok() { "ok" } else { "limit" },
            );
            assert_eq!(budget.report().unwrap().spill_bytes, 96 * 24);
            match rows {
                Ok(rows) => {
                    assert_ne!(limit, 64);
                    assert_eq!(rows, vec![["<urn:k>", "<urn:value>"]; 48 * 48]);
                }
                Err(error) => {
                    assert_eq!(limit, 64);
                    assert_eq!(error, QueryErrorKind::ResourceLimit);
                    assert_eq!(budget.report().unwrap().aborted_spill_bytes, 96 * 24);
                }
            }
        }
    }
}
