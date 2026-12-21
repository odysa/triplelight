//! Tight reservation ladders and exact admission boundaries for byte-retained runs.
use super::Scratch;
use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, QueryResult, query_with};
use triplelight::storage::MemorySnapshot;

fn fixture(case: &str) -> (String, Vec<Vec<&'static str>>) {
    let left = "(<urn:k> <urn:a> UNDEF) ".repeat(512) + "(<urn:k> UNDEF <urn:x>)";
    let n = if case == "flip" { 514 } else { 513 };
    let mut right = String::new();
    let mut expected = Vec::new();
    for i in 0..n {
        let matched = i >= n - 3;
        let wide = match case {
            "one" => i == 33,
            "equal" => (33..380).contains(&i),
            "over" => (33..381).contains(&i),
            "full" => true,
            _ => false,
        };
        let value = if wide {
            "\"abcdefg\""
        } else if matches!(case, "equal" | "over") && i == 32 {
            "\"xyz\""
        } else if i == n - 2 {
            r#""small"@en"#
        } else {
            "<urn:b>"
        };
        let z = if matched { "<urn:x>" } else { "<urn:y>" };
        if matched {
            expected.push(vec!["<urn:k>", value, z]);
        }
        right.push_str(&format!("(<urn:k> {value} {z}) "));
    }
    let query = format!(
        "SELECT ?k ?v ?z WHERE {{ VALUES (?k ?v ?z) {{ {left} }} \
            {{ SELECT ?k ?v ?z WHERE {{ VALUES (?k ?v ?z) {{ {right} }} }} }} }}"
    );
    (query, expected)
}

fn matches(
    snapshot: &MemorySnapshot,
    answer: QueryResult,
    ids: bool,
    expected: &[Vec<&str>],
) -> bool {
    let decoded = match (ids, answer) {
        (true, QueryResult::Ids(x)) => x.decode(snapshot),
        (false, rows @ QueryResult::Solutions { .. }) => rows,
        _ => return false,
    };
    let QueryResult::Solutions { vars, rows } = decoded else {
        return false;
    };
    vars.iter().map(|v| v.as_str()).eq(["k", "v", "z"])
        && rows.len() == expected.len()
        && rows.iter().zip(expected).all(|(row, terms)| {
            row.len() == terms.len()
                && row
                    .iter()
                    .zip(terms)
                    .all(|(slot, text)| slot.as_ref().is_some_and(|term| term.to_string() == *text))
        })
}

#[test]
fn exact_file_gate_and_every_tight_budget_preserve_typed_answers_or_refuse() {
    let scratch = Scratch::new("index");
    let snapshot = MemorySnapshot::from_ntriples(
        "<urn:s> <urn:p> \"xyz\" .\n<urn:s> <urn:p> \"abcdefg\" .\n".as_bytes(),
    )
    .unwrap();
    let mut failed = Vec::new();
    for case in ["plain", "flip", "one", "equal", "over", "full"] {
        let (query, expected) = fixture(case);
        for layout in ["raw", "raw_gate", "wire", "wire_gate"] {
            for raw_ids in [false, true] {
                for limit in [24576, 25600, 30720, 33167, 33168, 36864] {
                    let mut budget = MemoryBudget::new(limit)
                        .with_scratch_dir(&scratch.0)
                        .with_spill_rows(1)
                        .with_streaming_join_scratch(true, true)
                        .with_accounting();
                    if layout.starts_with("wire") {
                        budget = budget.with_inline_packed_spills();
                    }
                    if layout.ends_with("_gate") {
                        budget = budget.with_packed_join_index();
                    }
                    let opts = Options {
                        raw_ids,
                        memory_budget: Some(&budget),
                        ..Options::default()
                    };
                    let (status, rows, correct) = match query_with(&snapshot, &query, &opts) {
                        Ok(answer) => {
                            let count = match &answer {
                                QueryResult::Ids(ids) => ids.rows,
                                QueryResult::Solutions { rows, .. } => rows.len(),
                                _ => 0,
                            };
                            ("ok", count, matches(&snapshot, answer, raw_ids, &expected))
                        }
                        Err(e) if e.kind == QueryErrorKind::ResourceLimit => ("limit", 0, true),
                        Err(_) => ("other", 0, false),
                    };
                    let r = budget.report().unwrap();
                    let narrow = layout == "wire_gate" && matches!(case, "plain" | "flip" | "one");
                    let threshold = if narrow {
                        25600
                    } else if case == "flip" {
                        36864
                    } else {
                        33168
                    };
                    let valid = (status == "ok") == (limit >= threshold)
                        && r.peak_reserved_bytes <= limit
                        && r.peak_spill_bytes == r.spill_bytes
                        && r.aborted_spill_bytes
                            == if status == "limit" { r.spill_bytes } else { 0 };
                    let clean = r.reserved_bytes == 0
                        && r.live_spill_bytes == 0
                        && r.cleanup_failures == 0
                        && !r.saturated
                        && scratch.entries() == 0;
                    let line = format!(
                        "{case} {layout} {} {limit} {status} {rows} {} {} {} {} {} {} {} {} {} {} {} {} {}",
                        u8::from(raw_ids),
                        r.peak_reserved_bytes,
                        r.spill_bytes,
                        r.aborted_spill_bytes,
                        r.refusals,
                        r.refused_bytes,
                        r.unwound_bytes,
                        r.materialized_rows,
                        r.packed_index_selections,
                        r.packed_index_fallbacks,
                        r.packed_index_bytes,
                        u8::from(correct),
                        u8::from(valid),
                        u8::from(clean)
                    );
                    eprintln!("retained-check {line}");
                    if !(correct && valid && clean) {
                        failed.push(line);
                    }
                }
            }
        }
    }
    assert!(failed.is_empty(), "{failed:?}");
}

#[test]
fn both_length_encodings_preserve_owned_and_raw_answers_for_real_partitioned_queries() {
    let scratch = Scratch::new("file-lengths");
    let snapshot =
        MemorySnapshot::from_ntriples(r#"<urn:s> <urn:p> "abcdefg" ."#.as_bytes()).unwrap();
    let (mut left, mut right) = (String::new(), String::new());
    let mut terms = Vec::new();
    for i in 0..32 {
        let key = format!("<urn:key-{i}>");
        let value = format!("<urn:object-{i}>");
        for _ in 0..2 {
            left.push_str(&format!("({key} UNDEF <urn:x>) "));
            for term in [&value[..], r#""small"@en"#, r#""abcdefg""#] {
                terms.push([key.clone(), term.to_string(), "<urn:x>".to_string()]);
            }
        }
        left.push_str(&format!("({key} <urn:miss> UNDEF) "));
        right.push_str(&format!(
            r#"({key} {value} <urn:x>) ({key} "small"@en <urn:x>)
            ({key} "abcdefg" <urn:x>) ({key} <urn:other> <urn:y>) "#
        ));
    }
    let expected: Vec<Vec<_>> = terms
        .iter()
        .map(|row| row.iter().map(String::as_str).collect())
        .collect();
    let query = format!(
        "SELECT ?k ?v ?z WHERE {{ VALUES (?k ?v ?z) {{ {left} }}
        {{ SELECT ?k ?v ?z WHERE {{ VALUES (?k ?v ?z) {{ {right} }} }} }} }}"
    );
    let mut failures = Vec::new();
    for codec in 0..3 {
        for policy in [
            "bits",
            "dense",
            "contract",
            "single",
            "single_credit",
            "double",
            "double_credit",
            "tentative",
            "price1",
            "price4",
            "seek",
            "hold",
            "hold_priced",
            "pay0",
            "pay65535",
            "gate65535",
            "value0",
            "value1",
            "value128",
        ] {
            let dense = policy == "dense";
            for raw_ids in [false, true] {
                let budget = MemoryBudget::new(1 << 20)
                    .with_scratch_dir(&scratch.0)
                    .with_spill_rows(1)
                    .with_streaming_join_scratch(true, true)
                    .with_packed_join_index()
                    .with_accounting();
                let budget = match policy {
                    "bits" | "dense" => budget.with_spill_length_growth(dense),
                    "contract" => budget.with_contracting_spill_growth(),
                    "tentative" => budget.with_tentative_spill_growth(0),
                    "price1" => budget.with_tentative_spill_growth(1),
                    "price4" => budget.with_tentative_spill_growth(4),
                    "seek" => budget.with_checkpoint_spill_growth(0, false),
                    "hold" => budget.with_checkpoint_spill_growth(0, true),
                    "hold_priced" => budget.with_checkpoint_spill_growth(1, true),
                    "value0" => budget.with_observed_checkpoint_spill_growth(0, u16::MAX, 0),
                    "value1" => budget.with_observed_checkpoint_spill_growth(0, u16::MAX, 1),
                    "value128" => budget.with_observed_checkpoint_spill_growth(0, u16::MAX, 128),
                    "pay0" => budget.with_priced_checkpoint_spill_growth(0, 0),
                    "pay65535" => budget.with_priced_checkpoint_spill_growth(0, u16::MAX),
                    "gate65535" => budget.with_priced_checkpoint_spill_growth(1, u16::MAX),
                    _ => budget.with_repacking_spill_growth(
                        policy.starts_with("double"),
                        policy.ends_with("_credit"),
                    ),
                };
                let budget = match codec {
                    0 => budget,
                    1 => budget.with_packed_spills(),
                    _ => budget.with_inline_packed_spills(),
                };
                let opts = Options {
                    raw_ids,
                    memory_budget: Some(&budget),
                    ..Options::default()
                };
                let answer = query_with(&snapshot, &query, &opts);
                let ok = answer.is_ok_and(|a| matches(&snapshot, a, raw_ids, &expected));
                let r = budget.report().unwrap();
                let valid = ok
                    && r.spill_bytes > 0
                    && r.packed_index_selections + r.packed_index_fallbacks > 0
                    && r.peak_reserved_bytes <= budget.limit()
                    && r.refusals == 0
                    && r.reserved_bytes == 0
                    && r.live_spill_bytes == 0
                    && r.cleanup_failures == 0
                    && r.aborted_spill_bytes == 0
                    && scratch.entries() == 0;
                let line = match policy {
                    "bits" | "dense" => format!(
                        "length-sparql {codec} {dense} {raw_ids} {} {valid}",
                        expected.len()
                    ),
                    "contract" => format!(
                        "contract-sparql {codec} {raw_ids} {} {valid}",
                        expected.len()
                    ),
                    "tentative" | "price1" | "price4" => format!(
                        "trial-sparql {codec} {policy} {raw_ids} {} {valid}",
                        expected.len()
                    ),
                    "value0" | "value1" | "value128" => format!(
                        "observed-sparql {codec} {policy} {raw_ids} {} {valid}",
                        expected.len()
                    ),
                    "pay0" | "pay65535" | "gate65535" => format!(
                        "reprice-sparql {codec} {policy} {raw_ids} {} {valid}",
                        expected.len()
                    ),
                    "seek" | "hold" | "hold_priced" => format!(
                        "checkpoint-sparql {codec} {policy} {raw_ids} {} {valid}",
                        expected.len()
                    ),
                    _ => format!(
                        "repack-sparql {codec} {policy} {raw_ids} {} {valid}",
                        expected.len()
                    ),
                };
                eprintln!("{line}");
                if !valid {
                    failures.push(line)
                }
            }
        }
    }
    assert!(failures.is_empty(), "{failures:?}");
}
