//! A complete cross-product of the frozen spill record controls.
//! Reuse the join fixtures' owned output comparison for both API modes.
use super::{
    Scratch,
    join::{answers, query},
};
use triplelight::exec::{MemoryBudget, QueryErrorKind};
use triplelight::storage::MemorySnapshot;

struct Trial {
    name: &'static str,
    text: String,
    expected: Vec<Vec<String>>,
    kib: u64,
    streaming: bool,
    ids: bool,
}

fn panels() -> Vec<Trial> {
    let mut cases = Vec::new();
    let many = "(<urn:k> <urn:other>) ".repeat(4096) + "(<urn:k> UNDEF)";
    let few = r#"(<urn:k> "small"@en) (<urn:k> <urn:value>) (<urn:k> "small"@en)"#;
    for ids in [false, true] {
        for (name, text) in [("left", query(&many, few)), ("right", query(few, &many))] {
            for streaming in [false, true] {
                cases.push(Trial {
                    name,
                    text: text.clone(),
                    kib: 168,
                    ids,
                    streaming,
                    expected: [r#""small"@en"#, "<urn:value>", r#""small"@en"#]
                        .into_iter()
                        .map(|x| vec!["<urn:k>".to_owned(), x.to_owned()])
                        .collect(),
                });
            }
        }
        for name in ["sort", "short", "full"] {
            let mut expected = Vec::new();
            let mut values = String::new();
            for i in 0..2053 {
                let key = format!("<urn:k{}>", i % 7);
                let term = match name {
                    "short" => "\"x\"".to_owned(),
                    "full" => "\"abcdefg\"".to_owned(),
                    _ => format!("<urn:v{}>", i % 5),
                };
                values.push_str(&format!("({key} {term}) "));
                expected.push(vec![key, term]);
            }
            expected.sort();
            let text =
                format!("SELECT ?k ?v WHERE {{ VALUES (?k ?v) {{ {values} }} }} ORDER BY ?k ?v");
            cases.push(Trial {
                name,
                text,
                expected,
                kib: 1024,
                ids,
                streaming: false,
            });
        }
        let values = "(<urn:k> <urn:v>) ".repeat(2053);
        let text = format!(
            "SELECT ?k (GROUP_CONCAT(?raw) AS ?v) WHERE {{ VALUES (?k ?raw) {{ {values} }} }} GROUP BY ?k"
        );
        let literal = format!("\"{}\"", vec!["urn:v"; 2053].join(" "));
        let expected = vec![vec!["<urn:k>".to_owned(), literal]];
        cases.push(Trial {
            name: "group",
            text,
            expected,
            kib: 1024,
            ids,
            streaming: false,
        });
    }
    for kib in [64, 128, 512] {
        for streaming in [false, true] {
            let text = query(
                &"(<urn:k> UNDEF) ".repeat(48),
                &"(<urn:k> <urn:value>) ".repeat(48),
            );
            let expected = vec![vec!["<urn:k>".to_owned(), "<urn:value>".to_owned()]; 48 * 48];
            cases.push(Trial {
                name: "dense",
                text,
                expected,
                kib,
                ids: false,
                streaming,
            });
        }
    }
    cases
}

#[test]
fn record_shapes_match_typed_answers_and_cleanup_after_each_request() {
    let scratch = Scratch::new("record");
    let store = MemorySnapshot::from_ntriples(
        "<urn:s> <urn:p> \"x\" .\n<urn:s> <urn:p> \"abcdefg\" .\n".as_bytes(),
    )
    .unwrap();
    let cases = panels();
    let mut failed = Vec::new();
    assert_eq!(cases.len(), 22);
    for codec in ["raw", "tag", "typed"] {
        for trial in &cases {
            let mut budget = MemoryBudget::new(trial.kib << 10)
                .with_scratch_dir(&scratch.0)
                .with_accounting();
            if trial.name != "right" {
                budget = budget.with_spill_rows(1)
            }
            if trial.streaming {
                budget = budget.with_streaming_join_spill()
            }
            budget = match codec {
                "tag" => budget.with_packed_spills(),
                "typed" => budget.with_inline_packed_spills(),
                _ => budget,
            };
            let result = answers(&store, &trial.text, &budget, trial.ids);
            let expect_limit = match trial.name {
                "dense" => trial.kib == 64,
                "left" | "right" => !trial.streaming,
                _ => false,
            };
            let (status, rows, correct) = match result {
                Ok(rows) => ("ok", rows.len(), !expect_limit && rows == trial.expected),
                Err(QueryErrorKind::ResourceLimit) => ("limit", 0, expect_limit),
                Err(_) => ("error", 0, false),
            };
            let r = budget.report().unwrap();
            let clean = r.reserved_bytes == 0
                && r.live_spill_bytes == 0
                && r.cleanup_failures == 0
                && !r.saturated
                && scratch.entries() == 0;
            let valid = r.peak_reserved_bytes <= budget.limit()
                && r.spill_bytes > 0
                && r.peak_spill_bytes == r.spill_bytes
                && r.aborted_spill_bytes == if expect_limit { r.spill_bytes } else { 0 };
            let line = format!(
                "{} {codec} {} {} {} {status} {rows} {} {} {} {} {} {} {} {}",
                trial.name,
                u8::from(trial.streaming),
                u8::from(trial.ids),
                budget.limit(),
                r.spill_bytes,
                r.peak_reserved_bytes,
                r.aborted_spill_bytes,
                r.refusals,
                r.materialized_rows,
                u8::from(correct),
                u8::from(clean),
                u8::from(valid)
            );
            eprintln!("record-check {line}");
            if !(correct && clean && valid) {
                failed.push(line)
            }
        }
    }
    assert!(failed.is_empty(), "{failed:?}");
}
