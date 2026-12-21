    use super::*;
    use triplelight_rdf::{Literal, NamedNode};

    fn unified_directory(texts: &[&str]) -> Vec<u8> {
        let mut bytes = (texts.len() as u32).to_le_bytes().to_vec();
        for (i, text) in texts.iter().enumerate() {
            bytes.extend((8 + 2 * i as u64).to_le_bytes());
            bytes.extend(2u32.to_le_bytes());
            bytes.extend(8u32.to_le_bytes());
            bytes.extend(((1 << 60) | i as u64).to_be_bytes());
            bytes.extend((text.len() as u32).to_le_bytes());
            bytes.extend(text.as_bytes());
            bytes.extend([0; 32]);
        }
        bytes
    }

    fn directory_hash(bytes: &[u8]) -> [u8; 32] {
        Sha256::new().chain_update(UNIFIED_TAGGED_MAGIC).chain_update(bytes).finalize().into()
    }

    #[test]
    fn directory_reader_distinguishes_short_reads_from_invalid_lengths() {
        let large = format!("<urn:{}>", "x".repeat(64 * 1024));
        let raw = unified_directory(&["<urn:a>", &large]);
        let digest = directory_hash(&raw);
        let read = |actual, declared, expected| {
            let mut entries = Vec::new();
            DirectoryReader::new(&raw[..actual], declared, UNIFIED_TAGGED_MAGIC)
                .validate(Order::Unified, 12, expected, |entry| entries.push(entry))?;
            Ok::<_, io::Error>(entries)
        };
        let entries = read(raw.len(), raw.len(), digest).unwrap();
        assert_eq!(entries[1].last_text, large.as_bytes());
        for end in [0, 3, 15, 22, 30, 38, raw.len() / 2, raw.len() - 1] {
            assert_eq!(read(end, raw.len(), digest).err().unwrap().kind(), ErrorKind::UnexpectedEof);
            assert_eq!(read(raw.len(), end, digest).err().unwrap().kind(), ErrorKind::InvalidData);
        }
        assert_eq!(read(raw.len(), raw.len(), [0; 32]).err().unwrap().kind(), ErrorKind::InvalidData);
    }

    #[test]
    fn directory_validation_rejects_rehashed_invalid_entries_without_collecting_them() {
        let validate = |bytes: &[u8]| {
            DirectoryReader::new(bytes, bytes.len(), UNIFIED_TAGGED_MAGIC)
                .validate(Order::Unified, 12, directory_hash(bytes), drop)
        };
        let raw = unified_directory(&["<urn:a>", "<urn:b>"]);
        validate(&raw).unwrap();
        // Count, first offset, block length, ID length, last text length.
        for (start, forged) in [(0, u32::MAX), (4, 9), (12, 1), (12, u32::MAX), (16, 7), (28, 0), (28, u32::MAX)] {
            let mut damaged = raw.clone();
            damaged[start..start + 4].copy_from_slice(&forged.to_le_bytes());
            assert_eq!(validate(&damaged).unwrap_err().kind(), ErrorKind::InvalidData);
        }
        for text in ["<urn:a>", "<urn:0>", "_:b"] {
            assert!(validate(&unified_directory(&["<urn:a>", text])).is_err());
        }
        let mut trailing = raw;
        trailing.push(0);
        assert!(validate(&trailing).is_err());
    }

    #[test]
    fn encoder_byte_budget_changes_only_batching() {
        let mut writer = BlockWriter::new(Vec::new(), Order::Unified);
        let mut expected = Vec::new();
        // Charge three tiny fixture blocks as large ones. Verify the drain
        // points and byte order without allocating several maximum-size IRIs.
        for (n, size) in [LIMIT / 2 + 1, LIMIT / 2 + 1, MAX_TERM].into_iter().enumerate() {
            let id = TermId((1 << 60) | n as u64);
            let term: Term = NamedNode::new(format!("urn:item-{n}")).unwrap().into();
            expected.extend(Order::Unified.write_format().encode(&[(id, term.clone())], writer.pack_iri).unwrap());
            writer.push(id, term, size - 16).unwrap();
            writer.flush().unwrap();
            if n < 2 {
                assert_eq!(writer.entries.len(), n);
                assert_eq!(writer.pending_bytes, size);
            }
        }
        assert!(writer.pending.is_empty());
        assert_eq!(writer.pending_bytes, 0);
        assert_eq!(writer.out, expected);
    }
    fn legacy_dictionary(dir: &Path, entries: &[(u64, &str)]) -> StagedRuns {
        let mut bytes = b"RDFDIC01".to_vec();
        bytes.extend_from_slice(&(entries.len() as u64).to_le_bytes());
        let mut runs = StagedRuns::new();
        for (id, text) in entries {
            runs.write(&mut bytes, TermId(*id), text.as_bytes()).unwrap();
        }
        std::fs::write(dir.join("dictionary"), bytes).unwrap();
        runs
    }

    fn convert_fixture(dir: &Path, runs: StagedRuns) -> io::Result<([u8; 32], bool)> {
        runs.publish(&dir.join("dictionary"), dir)
    }

    #[test]
    fn replayed_text_matches_full_parsing_and_canonical_rendering() {
        let dir = std::env::temp_dir().join(format!("rdf-replay-text-{}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let raw = [
            "<urn:>", "<urn:é#>", "<urn:x#y#z>", "<urn:a><urn:b>", "<relative>",
            "<urn:a%2F>", "<urn:%>", "<http://[::1]>", "<http://[invalid]>",
            r"<urn:\u0041>", "<urn:bad space>", "<urn:x> ", "<urn:y",
            r#""x"@EN"#, r#""x"@en"#, r#""x"^^<http://www.w3.org/2001/XMLSchema#string>"#,
            r#""y\n\\z""#, "_:label", "<<( <urn:s> <urn:p> <urn:o> )>>", "<urn:z>",
        ];
        // One read buffer alternates raw IRIs and the general parser. These
        // records exercise only the reader, before kind and ordering checks.
        let rows = raw.map(|s| (1 << 60, s));
        legacy_dictionary(&dir, &rows);
        let (mut input, _) = read_legacy_header(&dir.join("dictionary")).unwrap();
        let mut text = Vec::new();
        let mut canonical = String::new();
        for value in raw {
            let expected = value.parse::<Term>().ok().filter(|term| term.to_string() == value);
            let result = read_legacy_record(&mut input, &mut text, &mut canonical);
            assert_eq!(result.ok().map(|(_, term)| term), expected, "{value:?}");
            assert_eq!(text, value.as_bytes());
        }
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn staging_detects_changed_ids_and_shifted_boundaries_at_equal_file_size() {
        let literal = 3 << 60;
        let iri = (1 << 60) | 1;
        for (name, entries, error) in [
            ("ordinal", [(iri + 1, "<urn:a>"), (literal, r#""abcde""#)], "record outside its staged kind range"),
            ("kind", [(literal, r#""abcde""#), (literal + 1, r#""abcdf""#)], "record outside its staged kind range"),
            ("long", [(iri, "<urn:aa>"), (literal, r#""abcd""#)], "record outside its staged kind range"),
            ("short", [(iri, "<urn:>"), (literal, r#""abcdef""#)], "staged dictionary range length mismatch"),
        ] {
            let dir = std::env::temp_dir().join(format!("rdf-dict-{name}-{}", std::process::id()));
            std::fs::create_dir(&dir).unwrap();
            let runs = legacy_dictionary(&dir, &[(iri, "<urn:a>"), (literal, r#""abcde""#)]);
            let changed = legacy_dictionary(&dir, &entries);
            assert_eq!(runs.bytes, changed.bytes);
            assert_eq!(convert_fixture(&dir, runs).unwrap_err().to_string(), error);
            assert!(dir.join("dictionary").exists());
            std::fs::remove_dir_all(dir).unwrap();
        }
    }

    #[test]
    fn fresh_dictionary_count_is_bounded_by_writer_and_file_size() {
        for count in [0, 100_000_000, 100_000_001, 364_803_889, u32::MAX as u64 + 1] {
            let minimum = 16 + 17 * count;
            check_staging_count(count, count, minimum).unwrap();
            assert!(check_staging_count(count, count, minimum - 1).is_err());
            assert!(check_staging_count(count, count + 1, minimum).is_err());
        }
        assert!(check_staging_count(u64::MAX, u64::MAX, u64::MAX).is_err());

        let dir = std::env::temp_dir().join(format!("rdf-dict-staging-{}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let path = dir.join("dictionary");
        let fixture = || legacy_dictionary(&dir, &[(1 << 60, "<urn:a>")]);
        let runs = fixture();
        assert_eq!(convert_fixture(&dir, StagedRuns::new()).unwrap_err().kind(), ErrorKind::InvalidData);
        let mut bytes = std::fs::read(&path).unwrap();
        bytes.pop();
        std::fs::write(&path, &bytes).unwrap();
        assert_eq!(convert_fixture(&dir, runs).unwrap_err().kind(), ErrorKind::UnexpectedEof);
        let runs = fixture();
        bytes.extend_from_slice(b">!");
        std::fs::write(&path, &bytes).unwrap();
        assert_eq!(convert_fixture(&dir, runs).unwrap_err().kind(), ErrorKind::InvalidData);

        let runs = fixture();
        bytes[8..16].copy_from_slice(&100_000_001u64.to_le_bytes());
        std::fs::write(&path, &bytes).unwrap();
        assert_eq!(convert_fixture(&dir, runs).unwrap_err().kind(), ErrorKind::InvalidData);
        assert_eq!(convert_legacy(&dir).unwrap_err().to_string(), "dictionary count too large");
        assert!(path.exists());
        assert!(!dir.join(UNIFIED_FILE).exists());
        std::fs::remove_dir_all(dir).unwrap();
    }

    /// Terms in the text order the external build writes: literals (`"`), IRIs (`<`), blank nodes (`_`), with IDs
    /// `(kind << 60) | rank`, the rank rising in that global text order.
    fn sample_terms() -> Vec<(u64, String)> {
        let mut texts: Vec<String> = (0..700).map(|i| format!("<urn:t{i:04}>")).collect();
        texts.extend((0..300).map(|i| format!("\"lit{i:04}\"")));
        texts.extend((0..40).map(|i| format!("_:b{i:02}")));
        // The same lexical value in its plain, language-tagged and typed forms, and an adjacent lang/typed pair.
        texts.extend(["\"a\"", "\"a\"@en", "\"a\"@en-us", "\"a\"^^<http://example.org/dt>", "\"a\"^^<http://www.w3.org/2001/XMLSchema#integer>"].map(String::from));
        texts.sort();
        texts.dedup();
        texts
            .into_iter()
            .enumerate()
            .map(|(n, t)| {
                let kind = match t.as_bytes()[0] {
                    b'<' => 1u64,
                    b'_' => 2,
                    _ => 3,
                };
                ((kind << 60) | n as u64, t)
            })
            .collect()
    }

    #[test]
    fn unified_validation_reuses_buffers_across_long_and_short_terms() {
        let dir = std::env::temp_dir().join(format!("rdf-unified-batches-{}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        // Cross the block encoder's batch boundary, then read a long term followed by a short one.
        let mut rows: Vec<_> = (0..9000u64)
            .map(|i| ((1 << 60) | i, format!("<urn:t{i:05}>")))
            .collect();
        rows.push(((1 << 60) | 9000, format!("<urn:y{}>", "a".repeat(1 << 20))));
        rows.push(((1 << 60) | 9001, "<urn:z>".to_owned()));
        let mut entries: Vec<_> = rows.iter().map(|(id, text)| (*id, text.as_str())).collect();
        let runs = legacy_dictionary(&dir, &entries);
        let (_, rdf12) = convert_fixture(&dir, runs).unwrap();
        assert!(!rdf12);
        let expected = dir.join("expected");
        write_index(&expected, Order::Unified, rows.iter().map(|(id, text)| {
            Ok((TermId(*id), text.parse::<Term>().unwrap()))
        })).unwrap();
        let actual = dir.join(UNIFIED_FILE);
        assert_eq!(std::fs::read(expected).unwrap(), std::fs::read(&actual).unwrap());
        let index = LazyIndex::open(&actual, Order::Unified).unwrap();
        assert_eq!(index.check_text_order().unwrap(), entries.len() as u64);
        let last = index.entries.last().unwrap();
        let tail = last.offset + last.length as u64 - 1;
        OpenOptions::new().write(true).open(&actual).unwrap().set_len(tail).unwrap();
        assert_eq!(index.check_text_order().unwrap_err().kind(), ErrorKind::UnexpectedEof);
        std::fs::remove_file(actual).unwrap();

        // A malformed short term after the large one still fails despite its valid kind prefix.
        entries.last_mut().unwrap().1 = "<urn:z";
        let runs = legacy_dictionary(&dir, &entries);
        assert_eq!(convert_fixture(&dir, runs).unwrap_err().kind(), ErrorKind::InvalidData);
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn unified_dictionary_answers_both_lookups_like_the_two_file_pair() {
        let root = std::env::temp_dir().join(format!("rdf-unified-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        let (a, b) = (root.join("unified"), root.join("pair"));
        std::fs::create_dir_all(&a).unwrap();
        std::fs::create_dir_all(&b).unwrap();
        let rows = sample_terms();
        let entries: Vec<(u64, &str)> = rows.iter().map(|(i, t)| (*i, t.as_str())).collect();
        let runs = legacy_dictionary(&a, &entries);
        legacy_dictionary(&b, &entries);
        convert_fixture(&a, runs).unwrap();
        convert_legacy(&b).unwrap();
        assert!(!a.join("dictionary").exists(), "legacy file removed");
        assert_eq!(std::fs::read_dir(&a).unwrap().count(), 1, "only the unified file remains");
        let unified = LazyIndex::open(&a.join(UNIFIED_FILE), Order::Unified).unwrap();
        let by_term = LazyIndex::open(&b.join("dictionary.term"), Order::Term).unwrap();
        let by_id = LazyIndex::open(&b.join("dictionary.id"), Order::Id).unwrap();
        for (id, text) in &rows {
            let from_unified = unified.find_term(text.as_bytes()).unwrap().expect("present");
            let from_pair = by_term.find(text.as_bytes()).unwrap().expect("present");
            assert_eq!(from_unified, from_pair, "{text}");
            assert_eq!(from_unified.0, TermId(*id));
            let (mut u, mut p) = (None, None);
            unified.with_id(TermId(*id), &mut |t| u = Some(t.into_owned())).unwrap();
            by_id.with_id(TermId(*id), &mut |t| p = Some(t.into_owned())).unwrap();
            assert_eq!(u, p, "{text}");
        }
        // Batched lookups in a scrambled order.
        let ids: Vec<TermId> = rows.iter().rev().step_by(7).map(|(i, _)| TermId(*i)).collect();
        let (mut got, mut want) = (vec![None; ids.len()], vec![None; ids.len()]);
        unified.with_ids(&ids, &mut |i, t| got[i] = Some(t.into_owned())).unwrap();
        by_id.with_ids(&ids, &mut |i, t| want[i] = Some(t.into_owned())).unwrap();
        assert_eq!(got, want);
        // Absent terms: before everything, between neighbours, after the last of a kind, wrong kind, empty and odd text.
        for absent in ["\"", "\"a\"@fr", "\"a\"^^<http://example.org/other>", "\"zzz\"", "<urn:t0000", "<urn:t0000>x", "<urn:t9999>", "<", "_:b00x", "_:zz", "_:", "", "x", "\"a"] {
            assert_eq!(unified.find_term(absent.as_bytes()).unwrap(), by_term.find(absent.as_bytes()).unwrap(), "{absent:?}");
            assert!(unified.find_term(absent.as_bytes()).unwrap().is_none(), "{absent:?}");
        }
        assert!(unified.with_id(TermId((1 << 60) | 99_999), &mut |_| ()).is_err());
        // IDs outside every dictionary run, such as the inline kind (15), are errors in both layouts: inline IDs never
        // reach the disk dictionary, they are resolved before it is consulted.
        for odd in [(15u64 << 60) | 5, 7, u64::MAX] {
            assert!(unified.with_id(TermId(odd), &mut |_| ()).is_err(), "{odd:#x}");
            assert!(by_id.with_id(TermId(odd), &mut |_| ()).is_err(), "{odd:#x}");
        }
        std::fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn unified_dictionary_with_a_missing_kind_still_finds_the_others() {
        let dir = std::env::temp_dir().join(format!("rdf-unified-missing-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        // No blank nodes at all, and the literal run is a single block.
        let runs = legacy_dictionary(&dir, &[((3 << 60) | 1, "\"x\""), ((1 << 60) | 2, "<urn:a>"), ((1 << 60) | 3, "<urn:b>")]);
        convert_fixture(&dir, runs).unwrap();
        let u = LazyIndex::open(&dir.join(UNIFIED_FILE), Order::Unified).unwrap();
        assert_eq!(u.find_term(b"<urn:b>").unwrap().unwrap().0, TermId((1 << 60) | 3));
        assert_eq!(u.find_term(b"\"x\"").unwrap().unwrap().0, TermId((3 << 60) | 1));
        assert!(u.find_term(b"_:b1").unwrap().is_none());
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn unified_conversion_rejects_disordered_or_mislabelled_input() {
        let root = std::env::temp_dir().join(format!("rdf-unified-bad-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        for (name, entries) in [
            // Text out of order inside a kind.
            ("unsorted", vec![((1u64 << 60) | 1, "<urn:b>"), ((1 << 60) | 2, "<urn:a>")]),
            // IRI text carrying a literal kind tag.
            ("mislabelled", vec![((3u64 << 60) | 1, "<urn:a>")]),
            // A kind split into two runs.
            ("split", vec![((1u64 << 60) | 1, "<urn:a>"), ((2 << 60) | 2, "_:b"), ((1 << 60) | 3, "<urn:c>")]),
        ] {
            let dir = root.join(name);
            std::fs::create_dir_all(&dir).unwrap();
            let runs = legacy_dictionary(&dir, &entries);
            assert!(convert_fixture(&dir, runs).is_err(), "{name} must be rejected");
        }
        std::fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn broken_text_order_fails_verify_but_id_lookups_still_work() {
        let dir = std::env::temp_dir().join(format!("rdf-unified-order-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        // Valid IDs, kinds and last text, but the text order inside the block is broken.
        let rows: Vec<io::Result<(TermId, Term)>> = [(1u64, "urn:c"), (2, "urn:a"), (3, "urn:b")]
            .iter()
            .map(|(n, iri)| Ok((TermId((1 << 60) | n), triplelight_rdf::NamedNode::new(*iri).unwrap().into())))
            .collect();
        let path = dir.join(UNIFIED_FILE);
        write_index_checked(&path, Order::Unified, rows.into_iter(), false).unwrap();
        let u = LazyIndex::open(&path, Order::Unified).unwrap();
        // The cheap load-time guard (kind, IDs, last text) holds, so ID lookups still answer.
        let mut seen = None;
        u.with_id(TermId((1 << 60) | 2), &mut |t| seen = Some(t.to_string())).unwrap();
        assert_eq!(seen.as_deref(), Some("<urn:a>"));
        // The exhaustive check, used by `verify`, rejects it.
        assert!(u.check_text_order().is_err());
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn unified_verification_rejects_duplicate_text_across_batches() {
        let dir = std::env::temp_dir().join(format!("rdf-dict-boundary-{}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let path = dir.join(UNIFIED_FILE);
        // Each individual block is sorted and all hashes and directory
        // entries agree. Only the first term of block 65 breaks the order.
        let boundary = 64 * 256u64;
        let rows = (0..boundary + 2).map(|n| {
            let text = if n == boundary { n - 1 } else { n };
            let iri = NamedNode::new(format!("urn:{text:05}")).unwrap();
            Ok((TermId((id_tag::IRI << 60) | n), iri.into()))
        });
        write_index_checked(&path, Order::Unified, rows, false).unwrap();
        let index = LazyIndex::open(&path, Order::Unified).unwrap();
        assert_eq!(index.entries.len(), 65);
        assert_eq!(index.check_text_order().unwrap_err().kind(), ErrorKind::InvalidData);
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn unified_dictionary_reports_a_corrupt_directory_or_block() {
        let dir = std::env::temp_dir().join(format!("rdf-unified-corrupt-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let rows = sample_terms();
        let entries: Vec<(u64, &str)> = rows.iter().map(|(i, t)| (*i, t.as_str())).collect();
        let runs = legacy_dictionary(&dir, &entries);
        convert_fixture(&dir, runs).unwrap();
        let path = dir.join(UNIFIED_FILE);
        let good = std::fs::read(&path).unwrap();
        // A flipped byte inside the first block: the directory still opens, the block read fails.
        let mut bad_block = good.clone();
        bad_block[20] ^= 0xff;
        std::fs::write(&path, &bad_block).unwrap();
        let u = LazyIndex::open(&path, Order::Unified).unwrap();
        assert_eq!(u.check_text_order().unwrap_err().kind(), ErrorKind::InvalidData);
        assert!(u.find_term(rows.iter().find(|(_, t)| t.starts_with('<')).unwrap().1.as_bytes()).is_err() || u.for_each(&mut |_, _| Ok(())).is_err());
        // A flipped byte in the directory fails at open; truncation fails at open.
        let mut bad_dir = good.clone();
        let n = bad_dir.len();
        bad_dir[n - 60] ^= 0xff;
        std::fs::write(&path, &bad_dir).unwrap();
        assert!(LazyIndex::open(&path, Order::Unified).is_err());
        std::fs::write(&path, &good[..good.len() / 2]).unwrap();
        assert!(LazyIndex::open(&path, Order::Unified).is_err());
        // The old two-file readers refuse a unified file and vice versa.
        std::fs::write(&path, &good).unwrap();
        assert!(LazyIndex::open(&path, Order::Id).is_err());
        assert!(LazyIndex::open(&path, Order::Term).is_err());
        std::fs::remove_dir_all(dir).unwrap();
    }

    /// Dictionary lookup A/B at the layer the Arrow decode uses (`with_ids` over result-sized batches, plus term
    /// lookups): a two-file store (`TL_BENCH_OLD`) against a unified one (`TL_BENCH_NEW`) built from the same data.
    /// `TL_BENCH_OLD=... TL_BENCH_NEW=... cargo test --release -p triplelight-storage dictionary_lookup_bench -- --ignored --nocapture`
    #[test]
    #[ignore]
    fn dictionary_lookup_bench_two_file_vs_unified() {
        use std::time::Instant;
        let old_dir = std::path::PathBuf::from(std::env::var("TL_BENCH_OLD").expect("TL_BENCH_OLD"));
        let new_dir = std::path::PathBuf::from(std::env::var("TL_BENCH_NEW").expect("TL_BENCH_NEW"));
        let old_id = LazyIndex::open(&old_dir.join("dictionary.id"), Order::Id).unwrap();
        let old_term = LazyIndex::open(&old_dir.join("dictionary.term"), Order::Term).unwrap();
        let unified = LazyIndex::open(&new_dir.join(UNIFIED_FILE), Order::Unified).unwrap();
        // A deterministic sample of IDs and their texts, in scrambled order like a join result.
        let mut ids = Vec::new();
        let mut n = 0u64;
        old_id.for_each(&mut |id, _| { n += 1; if n.is_multiple_of(13) { ids.push(id); } Ok(()) }).unwrap();
        let mut x = 0x9e37_79b9_7f4a_7c15u64;
        for i in (1..ids.len()).rev() {
            x ^= x << 13; x ^= x >> 7; x ^= x << 17;
            ids.swap(i, (x % (i as u64 + 1)) as usize);
        }
        let mut texts = vec![String::new(); ids.len()];
        old_id.with_ids(&ids, &mut |i, t| texts[i] = t.to_string()).unwrap();
        // Same answers first.
        let mut a = vec![None; ids.len()];
        let mut b = vec![None; ids.len()];
        old_id.with_ids(&ids, &mut |i, t| a[i] = Some(t.into_owned())).unwrap();
        unified.with_ids(&ids, &mut |i, t| b[i] = Some(t.into_owned())).unwrap();
        assert_eq!(a, b);
        for text in texts.iter().step_by(97) {
            assert_eq!(old_term.find(text.as_bytes()).unwrap(), unified.find_term(text.as_bytes()).unwrap());
        }
        let by_id = |ix: &LazyIndex, cold: bool| -> f64 {
            if cold { ix.clear_cache().unwrap(); }
            let t = Instant::now();
            for chunk in ids.chunks(4096) { ix.with_ids(chunk, &mut |_, t| { std::hint::black_box(t); }).unwrap(); }
            t.elapsed().as_nanos() as f64 / ids.len() as f64
        };
        let by_text = |find: &dyn Fn(&[u8]), cold: Option<&LazyIndex>| -> f64 {
            if let Some(ix) = cold { ix.clear_cache().unwrap(); }
            let t = Instant::now();
            for text in &texts { find(text.as_bytes()); }
            t.elapsed().as_nanos() as f64 / texts.len() as f64
        };
        // Blocks read and bytes read per cold by-ID pass (needs TRIPLELIGHT_TRACE_BLOCK_CACHE=1); slot 7 serves both.
        for (name, ix) in [("two-file", &old_id), ("unified", &unified)] {
            ix.clear_cache().unwrap();
            let before = super::super::disk_index::cache_trace_snapshot()[7];
            for chunk in ids.chunks(4096) { ix.with_ids(chunk, &mut |_, t| { std::hint::black_box(t); }).unwrap(); }
            let after = super::super::disk_index::cache_trace_snapshot()[7];
            eprintln!("cold by-ID pass, {name}: block misses {}, bytes read {} (trace slot 7)", after[1] - before[1], after[3] - before[3]);
        }
        let mut rows: Vec<(&str, Vec<f64>, Vec<f64>)> = vec![("by ID cold", vec![], vec![]), ("by ID warm", vec![], vec![]), ("by term cold", vec![], vec![]), ("by term warm", vec![], vec![])];
        for round in 0..5 {
            for variant in if round % 2 == 0 { [0, 1] } else { [1, 0] } {
                let (c1, w1, c2, w2) = if variant == 0 {
                    (by_id(&old_id, true), by_id(&old_id, false),
                     by_text(&|k| { std::hint::black_box(old_term.find(k).unwrap()); }, Some(&old_term)),
                     by_text(&|k| { std::hint::black_box(old_term.find(k).unwrap()); }, None))
                } else {
                    (by_id(&unified, true), by_id(&unified, false),
                     by_text(&|k| { std::hint::black_box(unified.find_term(k).unwrap()); }, Some(&unified)),
                     by_text(&|k| { std::hint::black_box(unified.find_term(k).unwrap()); }, None))
                };
                for (r, v) in rows.iter_mut().zip([c1, w1, c2, w2]) { if variant == 0 { r.1.push(v) } else { r.2.push(v) } }
            }
        }
        for (name, mut o, mut n) in rows {
            o.sort_by(f64::total_cmp);
            n.sort_by(f64::total_cmp);
            eprintln!("{name}: ns per lookup, median of 5 interleaved: two-file {:.0}, unified {:.0}, ratio {:.3}", o[2], n[2], n[2] / o[2]);
        }
    }

    #[test]
    fn dual_indexes_roundtrip_cross_blocks_and_report_corruption() {
        let dir = std::env::temp_dir().join(format!("rdf-lazy-dict-{}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let mut entries: Vec<(TermId, Term)> = (0..600)
            .map(|i| {
                (
                    TermId(1 + i),
                    NamedNode::new(format!("urn:t{i:04}")).unwrap().into(),
                )
            })
            .collect();
        entries.push((
            TermId(u64::MAX),
            Literal::new_simple_literal("short").into(),
        ));
        let id_path = dir.join("id");
        let term_path = dir.join("term");
        entries.sort_unstable_by_key(|(id, _)| id.0);
        write_index(&id_path, Order::Id, entries.clone().into_iter().map(Ok)).unwrap();
        entries.sort_unstable_by_key(|(_, t)| t.to_string());
        write_index(&term_path, Order::Term, entries.clone().into_iter().map(Ok)).unwrap();
        let shared = DictionaryCache::new();
        let ids = LazyIndex::open_shared(&id_path, Order::Id, Arc::clone(&shared)).unwrap();
        let terms = LazyIndex::open_shared(&term_path, Order::Term, shared).unwrap();
        for (id, term) in &entries {
            assert_eq!(
                terms.find(term.to_string().as_bytes()).unwrap(),
                Some((*id, term.clone()))
            );
            ids.with_id(*id, &mut |t| assert_eq!(t.into_owned(), *term))
                .unwrap();
        }
        let batch = [TermId(u64::MAX), TermId(1), TermId(599), TermId(1)];
        let mut found = vec![None; batch.len()];
        ids.with_ids(&batch, &mut |i, t| found[i] = Some(t.into_owned()))
            .unwrap();
        for (position, id) in batch.iter().enumerate() {
            assert_eq!(
                found[position],
                entries
                    .iter()
                    .find(|(candidate, _)| candidate == id)
                    .map(|(_, t)| t.clone())
            );
        }
        let mut called = false;
        assert!(ids.with_id(TermId(0), &mut |_| called = true).is_err());
        assert!(!called);
        assert!(terms.find(b"<urn:missing>").unwrap().is_none());
        drop(ids);
        drop(terms);
        let mut bytes = std::fs::read(&term_path).unwrap();
        bytes[8] ^= 1;
        std::fs::write(&term_path, &bytes).unwrap();
        let terms = LazyIndex::open(&term_path, Order::Term).unwrap();
        assert!(terms.find(entries[0].1.to_string().as_bytes()).is_err());
        drop(terms);
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn with_ids_sorted_fast_path_handles_duplicates_skips_errors_and_concurrent_reads() {
        // Gallop matches partition_point across sizes and target positions.
        for len in [0usize, 1, 2, 3, 7, 8, 16, 63, 64, 129] {
            let data: Vec<u64> = (0..len as u64).map(|i| i * 2 + 1).collect();
            for target in 0..=(len as u64 * 2 + 2) {
                assert_eq!(
                    gallop(&data, |&v| v < target),
                    data.partition_point(|&v| v < target),
                    "len={len} target={target}"
                );
            }
        }
        let dir = std::env::temp_dir().join(format!("rdf-lazy-sorted-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let rows = sample_terms();
        let entries: Vec<(u64, &str)> = rows.iter().map(|(i, t)| (*i, t.as_str())).collect();
        let runs = legacy_dictionary(&dir, &entries);
        convert_fixture(&dir, runs).unwrap();
        let index = Arc::new(LazyIndex::open(&dir.join(UNIFIED_FILE), Order::Unified).unwrap());
        let mut all_ids: Vec<TermId> = rows.iter().map(|(id, _)| TermId(*id)).collect();
        all_ids.sort_unstable();

        // Empty batch.
        index.with_ids(&[], &mut |_, _| panic!("empty batch must not invoke callback")).unwrap();

        // Sorted batch with duplicates and multi-block skips.
        let mut sorted_ids = Vec::new();
        for (k, &id) in all_ids.iter().enumerate() {
            if k % 17 == 0 || k == all_ids.len() - 1 {
                sorted_ids.push(id);
                if k % 34 == 0 {
                    sorted_ids.push(id);
                }
            }
        }
        let mut got = vec![None; sorted_ids.len()];
        index.with_ids(&sorted_ids, &mut |i, t| got[i] = Some(t.into_owned())).unwrap();
        for (pos, &id) in sorted_ids.iter().enumerate() {
            let mut single = None;
            index.with_id(id, &mut |t| single = Some(t.into_owned())).unwrap();
            assert_eq!(got[pos], single, "mismatch at {pos}");
        }

        // Unknown IDs in sorted batches: before first, gap inside a block, and past last.
        assert!(index.with_ids(&[TermId(1), all_ids[0]], &mut |_, _| ()).is_err());
        assert!(index.with_ids(&[all_ids[0], TermId((1 << 60) | 999_999)], &mut |_, _| ()).is_err());
        assert!(index.with_ids(&[all_ids[0], TermId(u64::MAX)], &mut |_, _| ()).is_err());

        // Concurrent readers hitting the same cached blocks under RwLock read locks.
        let sorted_ids = Arc::new(sorted_ids);
        let expected = Arc::new(got);
        let handles: Vec<_> = (0..4)
            .map(|_| {
                let ix = Arc::clone(&index);
                let ids = Arc::clone(&sorted_ids);
                let exp = Arc::clone(&expected);
                std::thread::spawn(move || {
                    for _ in 0..8 {
                        let mut out = vec![None; ids.len()];
                        ix.with_ids(&ids, &mut |i, t| out[i] = Some(t.into_owned())).unwrap();
                        assert_eq!(out, *exp);
                    }
                })
            })
            .collect();
        for h in handles {
            h.join().unwrap();
        }
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn check_text_order_with_ranges_detects_contiguous_and_gapped_kinds() {
        let dir = std::env::temp_dir().join(format!("rdf-dict-ranges-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let iri = |n: u64| TermId((id_tag::IRI << 60) | n);
        let lit = |n: u64| TermId((id_tag::LITERAL << 60) | n);
        // IRIs contiguous [1..=300] (spanning >1 block), literals have a gap (1000, 1002).
        let mut rows: Vec<io::Result<(TermId, Term)>> = (1..=300u64)
            .map(|n| Ok((iri(n), triplelight_rdf::NamedNode::new(format!("urn:i{n:04}")).unwrap().into())))
            .collect();
        rows.push(Ok((lit(1000), triplelight_rdf::Literal::new_simple_literal("a").into())));
        rows.push(Ok((lit(1002), triplelight_rdf::Literal::new_simple_literal("b").into())));
        let path = dir.join(UNIFIED_FILE);
        write_index(&path, Order::Unified, rows.into_iter()).unwrap();
        let index = LazyIndex::open(&path, Order::Unified).unwrap();
        let (count, ranges) = index.check_text_order_with_ranges().unwrap();
        assert_eq!(count, 302);
        assert_eq!(ranges[id_tag::IRI as usize], Some((iri(1).0, iri(300).0)));
        assert_eq!(ranges[id_tag::LITERAL as usize], None);
        assert_eq!(ranges[id_tag::BLANK_NODE as usize], None);
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn singleflight_concurrent_cold_misses_succeed_and_errors_do_not_deadlock() {
        let dir = std::env::temp_dir().join(format!("rdf-dict-singleflight-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let rows = sample_terms();
        let entries: Vec<(u64, &str)> = rows.iter().map(|(i, t)| (*i, t.as_str())).collect();
        let runs = legacy_dictionary(&dir, &entries);
        convert_fixture(&dir, runs).unwrap();
        let path = dir.join(UNIFIED_FILE);
        let index = Arc::new(LazyIndex::open(&path, Order::Unified).unwrap());
        let ids: Arc<Vec<TermId>> = Arc::new(rows.iter().map(|(id, _)| TermId(*id)).collect());
        let barrier = Arc::new(std::sync::Barrier::new(8));
        let handles: Vec<_> = (0..8)
            .map(|_| {
                let ix = Arc::clone(&index);
                let ids = Arc::clone(&ids);
                let bar = Arc::clone(&barrier);
                std::thread::spawn(move || {
                    bar.wait();
                    let mut out = vec![None; ids.len()];
                    ix.with_ids(&ids, &mut |i, t| out[i] = Some(t.to_string())).unwrap();
                    assert!(out.iter().all(Option::is_some));
                })
            })
            .collect();
        for h in handles {
            h.join().unwrap();
        }
        // Corrupt a block and clear cache: concurrent readers must all observe Err and never hang.
        let mut bytes = std::fs::read(&path).unwrap();
        bytes[12] ^= 0xff;
        std::fs::write(&path, &bytes).unwrap();
        index.clear_cache().unwrap();
        let bar = Arc::new(std::sync::Barrier::new(4));
        let mut sorted_ids = (*ids).clone();
        sorted_ids.sort_unstable();
        let first_id = sorted_ids[0];
        let handles: Vec<_> = (0..4)
            .map(|_| {
                let ix = Arc::clone(&index);
                let bar = Arc::clone(&bar);
                std::thread::spawn(move || {
                    bar.wait();
                    assert!(ix.with_id(first_id, &mut |_| ()).is_err());
                })
            })
            .collect();
        for h in handles {
            h.join().unwrap();
        }
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn packed_iris_use_existing_tags_and_decline_unprofitable_blocks() {
        let iris: Vec<_> = (1..=256).map(|i| {
            let term = NamedNode::new(format!("urn:customer:{i:012}")).unwrap();
            (TermId((id_tag::IRI << 60) | i), Term::from(term))
        }).collect();
        let format = BlockFormat::Tagged;
        let raw = format.encode(&iris, false).unwrap();
        let packed = format.encode(&iris, true).unwrap();
        assert_eq!(raw[0], term_block_codec::RAW);
        assert_eq!(packed[0], term_block_codec::ZSTD);
        assert!(packed.len() < raw.len());
        assert_eq!(term_block_codec::decode_tagged(&packed, true).unwrap(), iris);
        let short = [(TermId((id_tag::IRI << 60) | 1), Term::from(NamedNode::new("urn:z").unwrap()))];
        assert_eq!(format.encode(&short, false).unwrap(), format.encode(&short, true).unwrap());
        for old in [BlockFormat::Lean, BlockFormat::Fixed] {
            assert_eq!(old.encode(&iris, false).unwrap(), old.encode(&iris, true).unwrap());
        }
        let literals = [(TermId((id_tag::LITERAL << 60) | 1), Term::from(Literal::new_simple_literal("z".repeat(400))))];
        assert_eq!(format.encode(&literals, false).unwrap(), format.encode(&literals, true).unwrap());
    }
