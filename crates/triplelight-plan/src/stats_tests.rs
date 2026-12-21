use super::*;

fn sample() -> Stats {
    let mut t: Vec<[TermId; 3]> = Vec::new();
    for s in 1..200u64 {
        t.push([TermId(s), TermId(1000), TermId(5000 + s % 7)]);
        if s % 3 == 0 { t.push([TermId(s), TermId(1001), TermId(s)]) }
        if s % 5 == 0 { t.push([TermId(s), TermId(1002), TermId(9000 + s)]) }
    }
    t.sort();
    Stats::from_spo(t).unwrap()
}

#[test]
fn roundtrip_preserves_core_and_estimates() {
    let st = sample();
    let bytes = st.encode();
    let back = Stats::decode(&bytes, st.triple_count).unwrap();
    assert_eq!(back.encode(), bytes);
    assert_eq!((back.triple_count, back.subject_count), (st.triple_count, st.subject_count));
    let v = |i| Slot::Var(i);
    let c = |x| Slot::Const(TermId(x));
    for p in [TriplePattern { s: v(0), p: c(1000), o: v(1) }, TriplePattern { s: v(0), p: c(1001), o: v(0) },
              TriplePattern { s: v(0), p: c(1000), o: c(5003) }, TriplePattern { s: v(0), p: v(1), o: v(2) }] {
        assert_eq!(st.estimate_pattern(&p).rows.to_bits(), back.estimate_pattern(&p).rows.to_bits(), "{p:?}");
    }
    let bgp = [TriplePattern { s: v(0), p: c(1000), o: v(1) }, TriplePattern { s: v(0), p: c(1002), o: v(2) }];
    assert_eq!(st.estimate_bgp(&bgp).to_bits(), back.estimate_bgp(&bgp).to_bits());
}

/// A per-query clone shares the immutable synopsis instead of copying it (`cache_pattern_counts` then fills only
/// the clone's own caches).
#[test]
fn clone_shares_the_synopsis() {
    let st = sample();
    assert!(Arc::ptr_eq(&st.characteristic_sets, &st.clone().characteristic_sets));
}

#[test]
fn version_1_payload_decodes_without_pairs() {
    let st = sample();
    assert!(st.uses_char_pairs(), "sample has linked triples (1001 points at its own subject)");
    let v1 = st.encode_v1();
    let back = Stats::decode(&v1, st.triple_count).unwrap();
    assert!(back.char_pairs.is_empty() && !back.uses_char_pairs());
    // Re-encoding writes version 2 with an empty pair section.
    assert_eq!(&back.encode()[..8], STATS_FORMAT);
    // Its estimates are the pre-pairs ones: those of the original with pairs switched off.
    let mut off = st.clone();
    off.set_char_pairs(false);
    let v = |i| Slot::Var(i);
    let c = |x| Slot::Const(TermId(x));
    for bgp in [
        vec![TriplePattern { s: v(0), p: c(1000), o: v(1) }, TriplePattern { s: v(0), p: c(1002), o: v(2) }],
        vec![TriplePattern { s: v(0), p: c(1001), o: v(1) }, TriplePattern { s: v(1), p: c(1000), o: c(5003) }],
    ] {
        assert_eq!(off.estimate_bgp(&bgp).to_bits(), back.estimate_bgp(&bgp).to_bits(), "{bgp:?}");
    }
    // A version-1 payload with bytes after it is still rejected.
    let mut extra = v1.clone(); extra.push(0);
    assert_eq!(Stats::decode(&extra, st.triple_count).unwrap_err(), DecodeError::TrailingBytes);
}

#[test]
fn malformed_pairs_are_rejected() {
    let st = sample();
    let n_t = st.triple_count;
    let (&p, pp) = st.char_pairs.iter().next().unwrap();
    let mut too_many = st.clone();
    Arc::make_mut(&mut too_many.char_pairs).get_mut(&p).unwrap().other = st.predicates[&p].triples + 1;
    assert!(matches!(Stats::decode(&too_many.encode(), n_t), Err(DecodeError::Malformed(_))));
    let mut bad_set = st.clone();
    Arc::make_mut(&mut bad_set.char_pairs).get_mut(&p).unwrap().pairs[0].1 = st.characteristic_sets.len() as u32;
    assert!(matches!(Stats::decode(&bad_set.encode(), n_t), Err(DecodeError::Malformed(_))));
    let mut unknown = st.clone();
    Arc::make_mut(&mut unknown.char_pairs).insert(TermId(424242), pp.clone());
    assert!(matches!(Stats::decode(&unknown.encode(), n_t), Err(DecodeError::Malformed(_))));
}

#[test]
fn malformed_payloads_are_errors_not_panics() {
    let st = sample();
    let n_t = st.triple_count;
    let bytes = st.encode();
    for n in 0..bytes.len() { assert!(Stats::decode(&bytes[..n], n_t).is_err(), "prefix {n}") }
    let mut extra = bytes.clone(); extra.push(0);
    assert_eq!(Stats::decode(&extra, n_t).unwrap_err(), DecodeError::TrailingBytes);
    let mut bad = bytes.clone(); bad[0] ^= 1;
    assert_eq!(Stats::decode(&bad, n_t).unwrap_err(), DecodeError::BadMagic);
    // A huge declared length must be refused before allocating.
    let mut huge = bytes[..8 + 24 + 128 + 64].to_vec(); huge.extend_from_slice(&u64::MAX.to_le_bytes());
    assert!(Stats::decode(&huge, n_t).is_err());
    // A well-formed payload for a different base (wrong triple count) violates the invariants.
    assert!(matches!(Stats::decode(&bytes, n_t + 1), Err(DecodeError::Malformed(_))));
    // Well-formed bytes with an inconsistent total (as a checksum-valid but wrong file would carry).
    let mut skew = st.clone(); skew.subject_count += 1;
    assert!(matches!(Stats::decode(&skew.encode(), n_t), Err(DecodeError::Malformed(_))));
    let mut skew = st.clone(); skew.equality[0] += 1;
    assert!(matches!(Stats::decode(&skew.encode(), n_t), Err(DecodeError::Malformed(_))));
    // Review control: a predicate's frequency table cleared without rounds would report an exact zero for an
    // object that exists; the Misra-Gries total must reject it.
    let mut cleared = st.clone();
    Arc::make_mut(&mut cleared.predicates).get_mut(&TermId(1000)).unwrap().frequencies.counts.clear();
    assert!(matches!(Stats::decode(&cleared.encode(), n_t), Err(DecodeError::Malformed(_))));
    // An empty characteristic-set property map, and a set property whose totals disagree with the predicate.
    let mut empty_cs = st.clone();
    Arc::make_mut(&mut empty_cs.characteristic_sets)[0].properties.clear();
    assert!(matches!(Stats::decode(&empty_cs.encode(), n_t), Err(DecodeError::Malformed(_))));
    let mut moved = st.clone();
    let p = *moved.characteristic_sets[0].predicates.first().unwrap();
    { let prop = Arc::make_mut(&mut moved.characteristic_sets)[0].properties.get_mut(&p).unwrap();
      prop.triples += 1; prop.equality[0] += 1; prop.frequencies.rounds = 0;
      prop.frequencies.counts = BTreeMap::from([(TermId(1), prop.triples)]); }
    assert!(matches!(Stats::decode(&moved.encode(), n_t), Err(DecodeError::Malformed(_))));
    // Single-byte corruption anywhere: never a panic (it may still decode if it hits a plain counter).
    for i in 8..bytes.len() { let mut b = bytes.clone(); b[i] ^= 0xff; let _ = Stats::decode(&b, n_t); }
}

fn shard_openers<'a>(shards: &'a [Vec<[TermId; 3]>]) -> Vec<StatsShard<'a>> {
    shards
        .iter()
        .map(|rows| {
            let opener: StatsShard<'a> = Box::new(move || {
                let mut batch = TripleBatch::default();
                for &[s, p, o] in rows {
                    batch.cols[0].push(s);
                    batch.cols[1].push(p);
                    batch.cols[2].push(o);
                }
                Box::new(std::iter::once(Ok(batch)))
            });
            opener
        })
        .collect()
}

fn split_subject_aligned(triples: &[[TermId; 3]], target_shards: usize) -> Vec<Vec<[TermId; 3]>> {
    let len = triples.len();
    if len == 0 || target_shards <= 1 {
        return vec![triples.to_vec()];
    }
    let mut out = Vec::new();
    let mut start = 0usize;
    for k in 1..target_shards {
        let mut boundary = (len * k) / target_shards;
        if boundary <= start {
            continue;
        }
        while boundary < len && triples[boundary][0] == triples[boundary - 1][0] {
            boundary += 1;
        }
        if boundary > start {
            out.push(triples[start..boundary].to_vec());
            start = boundary;
        }
    }
    if start < len {
        out.push(triples[start..len].to_vec());
    }
    out
}

#[test]
fn misra_gries_merge_preserves_invariant_and_is_deterministic() {
    let check = |f: &Frequencies, expected_total: u64| {
        assert!(f.counts.len() <= HISTOGRAM_SIZE);
        assert!(f.counts.iter().all(|(k, &v)| k.0 != 0 && v > 0));
        let accounted = f.counts.values().sum::<u64>() + f.rounds * (HISTOGRAM_SIZE as u64 + 1);
        assert_eq!(accounted, expected_total);
    };
    let mut a = Frequencies::default();
    let mut b = Frequencies::default();
    let mut n_a = 0u64;
    let mut n_b = 0u64;
    for i in 1..=150u64 {
        let reps = if i % 10 == 0 { 5 } else { 1 };
        for _ in 0..reps {
            a.add(TermId(i));
            n_a += 1;
        }
    }
    for i in 50..=220u64 {
        let reps = if i % 7 == 0 { 4 } else { 1 };
        for _ in 0..reps {
            b.add(TermId(i));
            n_b += 1;
        }
    }
    check(&a, n_a);
    check(&b, n_b);

    let mut merged_1 = a.clone();
    merged_1.merge(&b);
    check(&merged_1, n_a + n_b);

    let mut merged_2 = a.clone();
    merged_2.merge(&b);
    assert_eq!(merged_1.rounds, merged_2.rounds);
    assert_eq!(merged_1.counts, merged_2.counts);

    let empty = Frequencies::default();
    let mut with_empty = merged_1.clone();
    with_empty.merge(&empty);
    assert_eq!(with_empty.rounds, merged_1.rounds);
    assert_eq!(with_empty.counts, merged_1.counts);

    let mut into_empty = Frequencies::default();
    into_empty.merge(&merged_1);
    assert_eq!(into_empty.rounds, merged_1.rounds);
    assert_eq!(into_empty.counts, merged_1.counts);
}

#[test]
fn from_shard_scans_matches_single_shard_byte_for_byte_without_overflow() {
    let iri = |n: u64| TermId((id_tag::IRI << 60) | n);
    let lit = |n: u64| TermId((id_tag::LITERAL << 60) | n);
    let inline = |n: u64| TermId((id_tag::INLINE << 60) | n);
    let (p_type, p_link, p_lit, p_inline) = (iri(1000), iri(1001), iri(1002), iri(1003));
    let mut triples = Vec::new();
    for s in 1..=120u64 {
        triples.push([iri(s), p_type, iri(5000 + s % 8)]);
        triples.push([iri(s), p_link, iri(1 + (s * 17) % 40)]);
        if s % 2 == 0 {
            triples.push([iri(s), p_lit, lit(1 + s % 10)]);
        }
        if s % 3 == 0 {
            triples.push([iri(s), p_inline, inline(1 + s % 5)]);
        }
    }
    triples.sort();
    triples.dedup();
    let single = Stats::from_spo(triples.clone()).unwrap();
    let single_bytes = single.encode();
    for n_shards in [1, 2, 4, 7, 32] {
        let mut shards = split_subject_aligned(&triples, n_shards);
        if n_shards > 1 {
            shards.insert(1, Vec::new());
        }
        let multi = Stats::from_shard_scans(shard_openers(&shards)).unwrap();
        multi.check_invariants(triples.len() as u64).unwrap();
        assert_eq!(multi.encode(), single_bytes, "n_shards={n_shards}");
        let back = Stats::decode(&multi.encode(), multi.triple_count).unwrap();
        assert_eq!(back.encode(), single_bytes);
    }
}

#[test]
fn from_shard_scans_with_mg_overflow_preserves_invariants_and_determinism() {
    let iri = |n: u64| TermId((id_tag::IRI << 60) | n);
    let (p_many, p_link) = (iri(2000), iri(2001));
    let mut triples = Vec::new();
    for s in 1..=250u64 {
        triples.push([iri(s), p_many, iri(10_000 + s % 200)]);
        triples.push([iri(s), p_link, iri(1 + (s * 31) % 250)]);
    }
    triples.sort();
    triples.dedup();
    let single = Stats::from_spo(triples.clone()).unwrap();
    let shards = split_subject_aligned(&triples, 4);
    assert!(shards.len() >= 2);
    let run1 = Stats::from_shard_scans(shard_openers(&shards)).unwrap();
    let run2 = Stats::from_shard_scans(shard_openers(&shards)).unwrap();
    run1.check_invariants(triples.len() as u64).unwrap();
    assert_eq!(run1.encode(), run2.encode());
    assert_eq!(Stats::decode(&run1.encode(), run1.triple_count).unwrap().encode(), run1.encode());
    assert_eq!(run1.triple_count, single.triple_count);
    assert_eq!(run1.subject_count, single.subject_count);
    assert_eq!(run1.equality, single.equality);
    assert_eq!(run1.objects.registers, single.objects.registers);
    assert_eq!(run1.char_pairs, single.char_pairs);
    assert_eq!(run1.predicates[&p_many].triples, single.predicates[&p_many].triples);
    assert_eq!(run1.predicates[&p_many].subjects, single.predicates[&p_many].subjects);
    assert_eq!(run1.predicates[&p_many].objects.registers, single.predicates[&p_many].objects.registers);
}

#[test]
fn from_shard_scans_rejects_unsorted_or_overlapping_shards() {
    let shards = vec![
        vec![[TermId(1), TermId(10), TermId(100)], [TermId(2), TermId(10), TermId(101)]],
        vec![[TermId(2), TermId(11), TermId(102)]],
    ];
    assert!(matches!(
        Stats::from_shard_scans(shard_openers(&shards)),
        Err(StatsError::UnsortedSpo)
    ));
}

#[test]
fn predicate_degrees_survive_sharding_and_the_existing_wire() {
    let mut shards = vec![Vec::new(), Vec::new()];
    for s in 1..=7 {
        let rows = &mut shards[usize::from(s > 3)];
        for (p, count) in [(20, 3), (21, 64), (22, 65), (23, 777)] {
            for o in 1..=count {
                if (s, p, o) != (1, 20, 3) {
                    rows.push([s, p, 1000 + o].map(TermId));
                }
            }
        }
    }
    let serial = Stats::from_spo(shards.iter().flatten().copied()).unwrap();
    let merged = Stats::from_shard_scans(shard_openers(&shards)).unwrap();
    let loaded = Stats::decode(&merged.encode(), merged.triple_count).unwrap();
    for stats in [&serial, &merged, &loaded] {
        assert!(stats.predicate_degree(TermId(100), false).is_none());
        let outward = stats.predicate_degree(TermId(20), false).unwrap();
        let inward = stats.predicate_degree(TermId(20), true).unwrap();
        assert_eq!((outward.roots(), outward.rows(), outward.fanout()), (7, 20, 3));
        assert_eq!((inward.roots(), inward.rows(), inward.fanout()), (3, 20, 7));
        assert!(inward.exact() && outward.exact());
        let boundary = stats.predicate_degree(TermId(21), true).unwrap();
        assert!(boundary.exact());
        assert_eq!(boundary.roots(), 64);
        for p in [TermId(22), TermId(23)] {
            let sketch = stats.predicate_degree(p, true).unwrap();
            assert!(!sketch.exact());
            assert!((65..=sketch.rows()).contains(&sketch.roots()));
            assert_eq!(Some(sketch), serial.predicate_degree(p, true));
            assert!(stats.predicate_degree(p, false).unwrap().exact());
        }
    }
}
