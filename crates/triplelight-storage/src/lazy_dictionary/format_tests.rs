use super::*;
use triplelight_rdf::{Literal, NamedNode};
/// Every unified format still in use reads back the same entries, and `RDFDID04` compresses literal blocks only.
#[test]
fn all_unified_formats_read_back_the_same_entries() {
    let mut rows: Vec<(TermId, Term)> = (0..700u64).map(|i| (TermId((1 << 60) | (i + 1)), NamedNode::new(format!("http://example.org/r/{i:05}")).unwrap().into())).collect();
    let words = ["red", "green", "blue", "cyan", "magenta", "yellow"];
    let mut lits: Vec<String> = (0..700u64).map(|i| (0..30).map(|k| words[((i + k * 5) % 6) as usize]).collect::<Vec<_>>().join(" ") + &format!(" {i:05}")).collect();
    lits.sort();
    rows.extend(lits.into_iter().enumerate().map(|(i, t)| (TermId((3 << 60) | (i as u64 + 1)), Literal::new_simple_literal(t).into())));
    let dir = std::env::temp_dir().join(format!("rdf-dict-formats-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir(&dir).unwrap();
    let mut sizes = Vec::new();
    for (format, magic) in [(BlockFormat::Fixed, b"RDFDID02"), (BlockFormat::Lean, b"RDFDID03"), (BlockFormat::Tagged, b"RDFDID04")] {
        let path = dir.join(format!("{format:?}"));
        FORMAT_OVERRIDE.with(|c| c.set(Some(format)));
        write_index(&path, Order::Unified, rows.iter().cloned().map(Ok)).unwrap();
        FORMAT_OVERRIDE.with(|c| c.set(None));
        assert_eq!(&std::fs::read(&path).unwrap()[..8], magic);
        let index = LazyIndex::open(&path, Order::Unified).unwrap();
        assert_eq!(index.format, format);
        let mut got = Vec::new();
        index.for_each(&mut |id, t| { got.push((id, t.clone())); Ok(()) }).unwrap();
        assert_eq!(got, rows, "{format:?}");
        assert_eq!(index.check_text_order().unwrap(), rows.len() as u64);
        sizes.push(std::fs::metadata(&path).unwrap().len());
    }
    assert!(sizes[1] < sizes[0] && sizes[2] < sizes[1], "each format is smaller than the last: {sizes:?}");
    std::fs::remove_dir_all(&dir).unwrap();
}

/// Writes `terms` as a unified dictionary in `format`: each kind's terms in text order, numbered in that order.
fn unified_index(path: &Path, format: BlockFormat, terms: Vec<Term>) -> (LazyIndex, Vec<(TermId, Term)>) {
    let mut texts: Vec<(u64, String, Term)> =
        terms.into_iter().map(|t| (text_kind(t.to_string().as_bytes()).unwrap(), t.to_string(), t)).collect();
    texts.sort_by(|a, b| (a.0, &a.1).cmp(&(b.0, &b.1)));
    let rows: Vec<(TermId, Term)> = texts.into_iter().enumerate().map(|(i, (k, _, t))| (TermId((k << 60) | (i as u64 + 1)), t)).collect();
    FORMAT_OVERRIDE.with(|c| c.set(Some(format)));
    write_index(path, Order::Unified, rows.iter().cloned().map(Ok)).unwrap();
    FORMAT_OVERRIDE.with(|c| c.set(None));
    (LazyIndex::open(path, Order::Unified).unwrap(), rows)
}

/// #167: a block the cache does not admit is walked in place; in every format it hands out exactly the terms the
/// decoded rows hold, IRIs, blank nodes and plain, tagged, typed and escaped literals alike, and an ID the block
/// lacks is refused.
#[test]
fn walked_blocks_answer_like_decoded_rows() {
    let mut terms: Vec<Term> = (0..600).map(|i| NamedNode::new(format!("http://example.org/r/{i:05}")).unwrap().into()).collect();
    terms.push(NamedNode::new("http://example.org/é").unwrap().into());
    terms.extend((0..40).map(|i| triplelight_rdf::BlankNode::new(format!("b{i}")).unwrap().into()));
    let xsd_int = NamedNode::new("http://www.w3.org/2001/XMLSchema#integer").unwrap();
    terms.extend((0..300).map(|i| Literal::new_simple_literal(format!("plain {i:04} tab\there \"q\" \\ nl\n é")).into()));
    terms.extend([
        Literal::new_language_tagged_literal("hallo", "de").unwrap().into(),
        Literal::new_typed_literal("5", xsd_int).into(),
    ]);
    let dir = std::env::temp_dir().join(format!("rdf-dict-walk-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir(&dir).unwrap();
    for format in [BlockFormat::Fixed, BlockFormat::Lean, BlockFormat::Tagged] {
        let (index, rows) = unified_index(&dir.join(format!("{format:?}")), format, terms.clone());
        assert!(index.entries.len() > 3, "several blocks");
        for block in 0..index.entries.len() {
            let bytes = index.read_verified(block, None).unwrap();
            let (decoded, _) = index.rows_of(block, &bytes).unwrap();
            let requests: Vec<_> = decoded.iter().enumerate().map(|(p, (id, _))| (block, p, *id)).collect();
            let mut walked = vec![None; decoded.len()];
            index.walk_block(block, &bytes, &requests, &mut |p, t| walked[p] = Some(t.into_owned())).unwrap();
            assert_eq!(walked, decoded.iter().map(|(_, t)| Some(t.clone())).collect::<Vec<_>>(), "{format:?} block {block}");
            let absent = TermId(decoded.last().unwrap().0 .0 + 1);
            assert!(index.walk_block(block, &bytes, &[(block, 0, absent)], &mut |_, _| {}).is_err(), "{format:?} block {block}");
        }
        // The output path, whatever the cache admits, resolves every ID to its term.
        let ids: Vec<TermId> = rows.iter().map(|(id, _)| *id).rev().collect();
        let mut got = vec![None; ids.len()];
        index.with_ids(&ids, &mut |p, t| got[p] = Some(t.into_owned())).unwrap();
        assert_eq!(got, rows.iter().rev().map(|(_, t)| Some(t.clone())).collect::<Vec<_>>(), "{format:?}");
    }
    std::fs::remove_dir_all(&dir).unwrap();
}

/// #177: a sealed dictionary's walk (`walk_sealed`, which parses only requested terms) hands out exactly what
/// `walk_block` and the decoded rows do, in every format, for every term including the first and last of each block
/// and the longest literal; refuses an ID the block lacks; and fails the same way on a truncated or reordered block.
#[test]
fn sealed_walk_answers_and_fails_like_the_full_walk() {
    let mut terms: Vec<Term> = (0..600).map(|i| NamedNode::new(format!("http://example.org/r/{i:05}")).unwrap().into()).collect();
    terms.extend((0..40).map(|i| triplelight_rdf::BlankNode::new(format!("b{i}")).unwrap().into()));
    terms.extend((0..300).map(|i| Literal::new_simple_literal(format!("plain {i:04} tab\there \"q\" \\ nl\n é")).into()));
    terms.push(Literal::new_simple_literal("x".repeat(20_000)).into());
    terms.push(Literal::new_language_tagged_literal("hallo", "de").unwrap().into());
    let dir = std::env::temp_dir().join(format!("rdf-dict-sealed-walk-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir(&dir).unwrap();
    for format in [BlockFormat::Fixed, BlockFormat::Lean, BlockFormat::Tagged] {
        let (index, _) = unified_index(&dir.join(format!("{format:?}")), format, terms.clone());
        for block in 0..index.entries.len() {
            let bytes = index.read_verified(block, None).unwrap();
            let (decoded, _) = index.rows_of(block, &bytes).unwrap();
            let requests: Vec<_> = decoded.iter().enumerate().map(|(p, (id, _))| (block, p, *id)).collect();
            let mut walked = vec![None; decoded.len()];
            index.walk_sealed(block, &bytes, &requests, &mut |p, t| walked[p] = Some(t.into_owned())).unwrap();
            assert_eq!(walked, decoded.iter().map(|(_, t)| Some(t.clone())).collect::<Vec<_>>(), "{format:?} block {block}");
            for one in [0, decoded.len() - 1] {
                let mut got = None;
                index.walk_sealed(block, &bytes, &[(block, 0, decoded[one].0)], &mut |_, t| got = Some(t.into_owned())).unwrap();
                assert_eq!(got.as_ref(), Some(&decoded[one].1), "{format:?} block {block} term {one}");
            }
            let absent = TermId(decoded.last().unwrap().0 .0 + 1);
            assert!(index.walk_sealed(block, &bytes, &[(block, 0, absent)], &mut |_, _| {}).is_err());
            // A block cut short, and a block offered as its neighbour's (wrong order against the directory), fail
            // on both walks with the same message.
            let first = &[(block, 0, decoded[0].0)];
            let cut = &bytes[..bytes.len() - 1];
            let full = index.walk_block(block, cut, first, &mut |_, _| {}).map_err(|e| e.to_string());
            let sealed = index.walk_sealed(block, cut, first, &mut |_, _| {}).map_err(|e| e.to_string());
            assert!(full.is_err() && full == sealed, "{format:?} block {block}: {full:?} vs {sealed:?}");
            if block + 1 < index.entries.len() {
                let full = index.walk_block(block + 1, &bytes, first, &mut |_, _| {}).map_err(|e| e.to_string());
                let sealed = index.walk_sealed(block + 1, &bytes, first, &mut |_, _| {}).map_err(|e| e.to_string());
                assert!(full.is_err() && full == sealed, "{format:?} block {block}+1: {full:?} vs {sealed:?}");
            }
        }
    }
    std::fs::remove_dir_all(&dir).unwrap();
}

/// #177 (Jianlin d7b22f80): the checksum-valid block with an invalid unrequested term now fails the seal's full
/// check, so no sealed base can hold it; the sealed walk itself, which trusts the seal, does not parse that term.
#[test]
fn an_invalid_unrequested_term_fails_the_seal() {
    let mut terms: Vec<Term> = (0..10).map(|i| NamedNode::new(format!("http://example.org/{i}")).unwrap().into()).collect();
    terms.push(NamedNode::new_unchecked("http://example.org/not an iri").into());
    let dir = std::env::temp_dir().join(format!("rdf-dict-seal-bad-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir(&dir).unwrap();
    for format in [BlockFormat::Fixed, BlockFormat::Lean, BlockFormat::Tagged] {
        let (index, rows) = unified_index(&dir.join(format!("{format:?}")), format, terms.clone());
        assert!(index.seal_verify().is_err(), "{format:?}");
        let bytes = index.read_verified(0, None).unwrap();
        assert!(index.walk_sealed(0, &bytes, &[(0, 0, rows[0].0)], &mut |_, _| {}).is_ok(), "{format:?}");
    }
    std::fs::remove_dir_all(&dir).unwrap();
}

/// #167, Jianlin 100f4a05: a checksum-valid block holding an invalid term fails to load on both paths, even when
/// only a valid term of it is requested.
#[test]
fn an_invalid_unrequested_term_fails_the_walk_and_the_decode() {
    let mut terms: Vec<Term> = (0..10).map(|i| NamedNode::new(format!("http://example.org/{i}")).unwrap().into()).collect();
    terms.push(NamedNode::new_unchecked("http://example.org/not an iri").into());
    let dir = std::env::temp_dir().join(format!("rdf-dict-walk-bad-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir(&dir).unwrap();
    for format in [BlockFormat::Fixed, BlockFormat::Lean, BlockFormat::Tagged] {
        let (index, rows) = unified_index(&dir.join(format!("{format:?}")), format, terms.clone());
        let bytes = index.read_verified(0, None).unwrap();
        assert!(index.rows_of(0, &bytes).is_err(), "{format:?}");
        assert!(index.walk_block(0, &bytes, &[(0, 0, rows[0].0)], &mut |_, _| {}).is_err(), "{format:?}");
        assert!(index.with_ids(&[rows[0].0], &mut |_, _| {}).is_err(), "{format:?}");
    }
    std::fs::remove_dir_all(&dir).unwrap();
}
