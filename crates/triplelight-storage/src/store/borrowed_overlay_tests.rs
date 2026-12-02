use super::*;
use triplelight_rdf::{NamedNode, Triple};

#[test]
fn borrowed_rows_only_bypass_an_empty_delta() {
    let a = Triple::new(NamedNode::new("urn:a").unwrap(), NamedNode::new("urn:p").unwrap(), NamedNode::new("urn:o").unwrap());
    let b = Triple::new(NamedNode::new("urn:b").unwrap(), NamedNode::new("urn:p").unwrap(), NamedNode::new("urn:o").unwrap());
    let base = Arc::new(MemorySnapshot::from_triples([a.clone()]));
    let p = base.lookup(&a.predicate.clone().into()).unwrap().unwrap();
    let original = Overlay::from_base(base);
    assert_eq!(original.matching_tail(Perm::Pso, &[p]).unwrap().len(), 1);
    assert!(original.matching_tail(Perm::Pso, &[]).is_none(), "an empty prefix has no tail view");
    let (added, _) = original.with_changes(&[(Change::Insert, b.clone())]).unwrap();
    assert!(added.matching_tail(Perm::Pso, &[p]).is_none());
    assert_eq!(added.count(Perm::Spo, &[]).unwrap(), 2);
    let (deleted, _) = original.with_changes(&[(Change::Delete, a)]).unwrap();
    assert!(deleted.matching_tail(Perm::Pso, &[p]).is_none());
    assert_eq!(deleted.count(Perm::Spo, &[]).unwrap(), 0);
    let (restored, _) = added.with_changes(&[(Change::Delete, b)]).unwrap();
    assert_eq!(restored.matching_tail(Perm::Pso, &[p]).unwrap().len(), 1);
}

/// #111: a range the delta doesn't touch takes the base's direct paths; every answer still equals the merged
/// view's. Checked against the full merged scan for every order and every prefix of length 0 to 2, built from base
/// IDs, IDs first seen in the delta (a query constant that exists only in the delta) and an ID nothing uses.
#[test]
fn untouched_ranges_answer_like_the_merged_view() {
    let iri = |s: String| NamedNode::new(format!("urn:{s}")).unwrap();
    let tr = |s: u32, p: u32, o: u32| Triple::new(iri(format!("s{s}")), iri(format!("p{p}")), iri(format!("o{o}")));
    let base = Arc::new(MemorySnapshot::from_triples((0..40).flat_map(|s| (0..3).map(move |p| tr(s, p, (s * 7 + p) % 11)))));
    let original = Overlay::from_base(base);
    // Changes touch subjects 3 and 4, predicate 2 of subject 5, and a brand-new subject, predicate and object.
    let changes = vec![(Change::Delete, tr(3, 0, 21 % 11)), (Change::Insert, tr(4, 1, 99)), (Change::Delete, tr(5, 2, 37 % 11)),
                       (Change::Insert, tr(500, 77, 3))];
    let (o, _) = original.with_changes(&changes).unwrap();
    let rows_in = |perm: Perm| {
        let mut rows: Vec<[TermId; 3]> = o.scan(Perm::Spo, &[]).flat_map(|b| { let b = b.unwrap(); (0..b.len()).map(move |i| key(perm, [b.cols[0][i], b.cols[1][i], b.cols[2][i]])).collect::<Vec<_>>() }).collect();
        rows.sort();
        rows
    };
    let mut ids: Vec<TermId> = rows_in(Perm::Spo).iter().flat_map(|r| r.iter().copied()).collect();
    ids.push(TermId(123_456)); // an ID nothing uses
    ids.sort(); ids.dedup();
    for perm in Perm::ALL {
        let all = rows_in(perm);
        let mut prefixes: Vec<Vec<TermId>> = vec![vec![]];
        prefixes.extend(ids.iter().map(|&a| vec![a]));
        prefixes.extend(all.iter().map(|r| vec![r[0], r[1]]));
        prefixes.push(vec![TermId(123_456), ids[0]]);
        for prefix in prefixes {
            let want: Vec<[TermId; 3]> = all.iter().filter(|r| r[..prefix.len()] == prefix[..]).copied().collect();
            let got: Vec<[TermId; 3]> = o.scan(perm, &prefix).flat_map(|b| { let b = b.unwrap(); (0..b.len()).map(move |i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]]).collect::<Vec<_>>() }).collect();
            let label = format!("{perm:?} {prefix:?}");
            assert_eq!(got, want, "scan {label}"); // batches are in key order
            assert_eq!(o.count(perm, &prefix).unwrap(), want.len() as u64, "count {label}");
            if let Some(rows) = o.matching_rows(perm, &prefix) { assert_eq!(rows, &want[..], "rows {label}") }
            if let (Some(tail), false) = (o.matching_tail(perm, &prefix), prefix.is_empty()) {
                assert_eq!(tail.iter().map(|t| [prefix[0], t[0], t[1]]).collect::<Vec<_>>(), want, "tail {label}");
            }
            if prefix.len() < 3 {
                let next: Vec<TermId> = want.iter().map(|r| r[prefix.len()]).collect();
                for target in [TermId(0), ids[ids.len() / 2], TermId(u64::MAX)] {
                    assert_eq!(o.seek(perm, &prefix, target).unwrap(), next.iter().copied().find(|&v| v >= target), "seek {label} {target:?}");
                    let from: Vec<[TermId; 3]> = o.scan_from(perm, &prefix, target).flat_map(|b| { let b = b.unwrap(); (0..b.len()).map(move |i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]]).collect::<Vec<_>>() }).collect();
                    let want_from: Vec<[TermId; 3]> = want.iter().filter(|r| r[prefix.len()] >= target).copied().collect();
                    assert_eq!(from, want_from, "scan_from {label} {target:?}");
                }
            }
        }
    }
    // The point of the change: an untouched range keeps the base's borrowed view; a touched one doesn't.
    let p0 = o.lookup(&iri("p0".into()).into()).unwrap().unwrap();
    let s3 = o.lookup(&iri("s3".into()).into()).unwrap().unwrap();
    let s10 = o.lookup(&iri("s10".into()).into()).unwrap().unwrap();
    assert!(o.matching_rows(Perm::Spo, &[s10]).is_some() || original.matching_rows(Perm::Spo, &[s10]).is_none());
    assert!(o.matching_rows(Perm::Spo, &[s3]).is_none());
    assert!(o.matching_tail(Perm::Pso, &[p0]).is_none(), "p0 lost a triple");
}

#[test]
fn first_keys_follow_the_delta() {
    let t = |s: &str, o: &str| Triple::new(NamedNode::new(s).unwrap(), NamedNode::new("urn:p").unwrap(), NamedNode::new(o).unwrap());
    let base = Arc::new(MemorySnapshot::from_triples([t("urn:a", "urn:x"), t("urn:b", "urn:x")]));
    let original = Overlay::from_base(base);
    let id = |o: &Overlay, s: &str| o.lookup(&NamedNode::new(s).unwrap().into()).unwrap().unwrap();
    assert_eq!(original.first_keys(Perm::Spo).unwrap(), vec![id(&original, "urn:a"), id(&original, "urn:b")]);
    // Deleting a's only triple removes it as a subject; inserting c adds a subject and an object.
    let (changed, _) = original.with_changes(&[(Change::Delete, t("urn:a", "urn:x")), (Change::Insert, t("urn:c", "urn:y"))]).unwrap();
    let mut subjects = vec![id(&changed, "urn:b"), id(&changed, "urn:c")];
    subjects.sort();
    assert_eq!(changed.first_keys(Perm::Spo).unwrap(), subjects);
    assert_eq!(changed.first_keys(Perm::Sop).unwrap(), subjects);
    let mut objects = vec![id(&changed, "urn:x"), id(&changed, "urn:y")];
    objects.sort();
    assert_eq!(changed.first_keys(Perm::Osp).unwrap(), objects);
}
