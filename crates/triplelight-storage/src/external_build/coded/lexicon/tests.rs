use super::*;
use crate::{
    DiskSnapshot,
    base_format::expand_id,
    external_build::{Builder, MEMORY, Rows, coded::Input},
    lazy_dictionary::UNIFIED_FILE,
};
use std::{
    collections::{BTreeMap, BTreeSet},
    os::unix::fs::FileExt,
};
use triplelight_rdf::{BlankNode, Literal, NamedNode, Term};

fn terms() -> Vec<String> {
    let mut values = vec!["<urn:s>".to_owned(), "<urn:p>".to_owned()];
    // Canonical escaping and IRI prefix ordering differ from lexical
    // order in a number of source formats. Repeat aliases across chunks.
    let shared = "x".repeat(310);
    for i in 0..2200 {
        let j = (i * 217) % 457;
        let term: Term = match i % 5 {
            0 => NamedNode::new(format!("urn:Q{j}")).unwrap().into(),
            1 => Literal::new_language_tagged_literal(format!("β\n\"{j}\""), "fr")
                .unwrap()
                .into(),
            2 => Literal::new_simple_literal(format!("{shared}{j}")).into(),
            3 => BlankNode::new(format!("node{j}")).unwrap().into(),
            _ => NamedNode::new(format!("urn:long:{shared}{j}"))
                .unwrap()
                .into(),
        };
        values.push(term.to_string());
    }
    values.extend_from_within(0..160);
    #[cfg(feature = "rdf-12")]
    for direction in [
        triplelight_rdf::BaseDirection::Ltr,
        triplelight_rdf::BaseDirection::Rtl,
    ] {
        values.push(
            Literal::new_directional_language_tagged_literal("hello", "en", direction)
                .unwrap()
                .to_string(),
        );
    }
    values
}

fn collect(path: &Path, strings: &[String]) -> Runs {
    let mut collector = Collector::new(path, 12 << 10).unwrap();
    for (i, term) in strings.iter().enumerate() {
        collector.push(i as u32, term.as_bytes()).unwrap();
    }
    collector.finish().unwrap()
}

#[test]
fn coded_ids_match_independent_global_text_ranks_in_overlapping_runs() {
    let dir = std::env::temp_dir().join(format!("triplelight-lex-rank-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let strings = terms();
    let ordered: BTreeSet<_> = strings.iter().collect();
    let expected: BTreeMap<_, _> = ordered
        .into_iter()
        .enumerate()
        .map(|(i, term)| {
            let tag = match term.as_bytes()[0] {
                b'<' => 1u64,
                b'_' => 2,
                b'"' => 3,
                _ => panic!(),
            };
            (term, tag << 60 | i as u64)
        })
        .collect();
    let runs = collect(&dir, &strings);
    assert!(chains(&runs.by_kind[2]).len() > 1);
    let mut table = Translation::Compact(vec![0; strings.len()]);
    let (count, _) = runs.write(&dir, &mut table).unwrap();
    assert_eq!(expected.len(), count as usize);
    let Translation::Compact(ids) = table else {
        unreachable!()
    };
    for (term, id) in strings.iter().zip(ids) {
        assert_eq!(expand_id(id), expected[term]);
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn fallback_and_stitched_stores_match_an_uncompressed_dictionary_byte_for_byte() {
    crate::external_build::keep_orders_on_this_thread(crate::base_format::ALL_ORDERS);
    let root =
        std::env::temp_dir().join(format!("triplelight-lex-fallback-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let strings = terms();
    let mut reference = None;
    for mode in ["legacy", "stitched", "replay"] {
        let dir = root.join(mode);
        fs::create_dir(&dir).unwrap();
        let mut builder = Builder::with_budget(&dir, MEMORY).unwrap();
        let mut edges = (0..strings.len() as u32).map(|code| Ok([0, 1, code]));
        let input = Input {
            count: strings.len(),
            compact: mode == "stitched",
            triples: &mut edges,
        };
        match mode {
            "legacy" => {
                for (i, term) in strings.iter().enumerate() {
                    builder.push_terms([term.clone()], i as u64).unwrap();
                }
                builder
                    .finish_rows(&dir, MEMORY, Rows::Dictionary(input), 1)
                    .unwrap();
            }
            "stitched" => {
                let runs = collect(builder.scratch_dir(), &strings);
                assert!(runs.fits(MEMORY));
                builder
                    .finish_stitched(input, runs, &dir, MEMORY, 2)
                    .unwrap();
            }
            _ => {
                let runs = collect(builder.scratch_dir(), &strings);
                assert!(!runs.fits(1 << 20));
                builder.replay(runs).unwrap();
                builder
                    .finish_rows(&dir, MEMORY, Rows::Dictionary(input), 1)
                    .unwrap();
            }
        }
        DiskSnapshot::open(&dir).unwrap().verify().unwrap();
        let files: BTreeMap<_, _> = fs::read_dir(&dir)
            .unwrap()
            .map(|entry| {
                let entry = entry.unwrap();
                (entry.file_name(), fs::read(entry.path()).unwrap())
            })
            .collect();
        if let Some(prior) = &reference {
            assert_eq!(&files, prior);
        }
        reference = Some(files);
    }
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn corruption_and_publication_races_cannot_install_a_manifest() {
    let root = std::env::temp_dir().join(format!("triplelight-lex-errors-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    for i in 0..5 {
        let dir = root.join(i.to_string());
        fs::create_dir(&dir).unwrap();
        let builder = Builder::with_budget(&dir, MEMORY).unwrap();
        let strings = ["<urn:s>".to_owned(), "<urn:p>".to_owned()];
        let runs = collect(builder.scratch_dir(), &strings);
        let file = dir.join(UNIFIED_FILE);
        match i {
            0 => runs.file.set_len(runs.bytes - 1).unwrap(),
            1 => runs.file.set_len(runs.bytes + 1).unwrap(),
            2 => runs.file.write_all_at(&[0xff], 8).unwrap(),
            3 => fs::write(&file, b"retained").unwrap(),
            _ => {}
        };
        let mut triples = std::iter::once(Ok([0, 1, if i == 4 { 2 } else { 0 }]));
        let input = Input {
            count: 2,
            compact: true,
            triples: &mut triples,
        };
        assert!(
            builder
                .finish_stitched(input, runs, &dir, MEMORY, 1)
                .is_err()
        );
        assert!(!dir.join("MANIFEST").exists());
        assert_eq!(fs::read_dir(&dir).unwrap().count(), usize::from(i == 3));
        if i == 3 {
            assert_eq!(fs::read(&file).unwrap(), b"retained");
        }
    }
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn strict_literal_boundaries_need_no_replay_even_with_duplicate_codes() {
    let dir = std::env::temp_dir().join(format!("triplelight-lex-count-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let values: Vec<_> = (0..2_000)
        .flat_map(|i| [format!("\"{i:06}\""), format!("\"{i:06}\"")])
        .collect();
    let runs = collect(&dir, &values);
    let streams = chains(&runs.by_kind[2]);
    assert_eq!(streams.len(), 1);
    assert!(streams[0].len() > 1);
    assert!(streams[0].array_windows().all(|[a, b]| a.last < b.first));
    assert_eq!(runs.literals().unwrap(), 2_000);
    runs.discard().unwrap();
    fs::remove_dir_all(dir).unwrap();
}
