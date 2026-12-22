use super::*;
use crate::radical::PredicateMode::{Cuts, Flat, Guarded, Sampled};

fn fixture(mut rows: Vec<Triple>, cap: usize) {
    rows.sort_unstable();
    let mut sorted = rows.clone();
    sorted.dedup();
    sorted.sort_unstable_by_key(|&[s, p, o]| [p, o, s]);
    let left = || rows.iter().copied().map(Ok);
    let right = || sorted.iter().copied().map(Ok);
    let (mut plain, report) = Relation::migrate(left(), right(), cap).unwrap();
    let mut p = Vec::new();
    for group in sorted.chunk_by(|a, b| a[1..] == b[1..]) {
        p.push(group[0][1]);
    }
    let count = &report.counts;
    let upper = WirePlan::new(
        sorted.len().max(1),
        count.subjects.max(1),
        count.predicates.max(1),
        cap,
    )
    .unwrap();
    let tight = receipt(&rows, &sorted, cap, &report);
    let mut common = None;
    for mode in [Flat, Cuts, Sampled, Guarded] {
        plain.p = crate::radical::Predicates::build(&p, mode);
        let mut expected = Vec::new();
        plain.write(&mut expected).unwrap();
        let bound = upper.with_predicates(mode).required();
        for plan in [upper.with_predicates(mode), tight.with_predicates(mode)] {
            let required = plan.required();
            assert_eq!(required[0], bound[0]);
            assert!(required[1] <= bound[1]);
            let mut f = temporary();
            let work = Relation::migrate_wire(left(), right(), &mut f, plan, required).unwrap();
            assert_eq!(work.predicate_mode, plain.predicate_mode());
            assert!(work.bytes <= required[1]);
            let shared = [work.moved, work.object_reads, work.refills];
            assert_eq!(*common.get_or_insert(shared), shared);
            let mut actual = Vec::new();
            f.rewind().unwrap();
            f.read_to_end(&mut actual).unwrap();
            assert!(actual == expected);
            f.rewind().unwrap();
            let (db, _) = Relation::open_reader_with(
                &mut f,
                work.bytes,
                Validation::Smaller,
                CycleCheck::Walk,
            )
            .unwrap();
            let mut triples = rows.iter().copied().collect::<BTreeSet<_>>().into_iter();
            db.visit(ORDERS[0], &[], 0, None, &mut Work::default(), &mut |t| {
                assert_eq!(triples.next(), Some(t));
                true
            });
            assert_eq!(triples.next(), None);
        }
    }
}

#[test]
fn guarded_and_upper_images_match_all_predicate_forms() {
    fixture(vec![], 3);
    fixture(vec![[0, 0, 0], [0, 0, 0], [u64::MAX, 0, 0]], 1);
    for n in [63, 511, 512, 513, 1025, 2049] {
        fixture(
            (0..n)
                .map(|i| [i % 11, if i < 32 { u64::MAX } else { i / 2 }, i * 89])
                .collect(),
            3,
        );
        fixture(
            (0..n)
                .map(|i| [i / 5, if i < 17 { u64::MAX } else { 0 }, i % 1000])
                .collect(),
            64,
        );
    }
}

#[test]
fn published_upper_bound_and_early_admission() {
    let raw = WirePlan::new(1_253_567_798, 92_498_623, 8604, 65536).unwrap();
    let [m, b] = raw.required();
    assert_eq!(b, 42_375_408_557);
    for choice in [Guarded, Sampled] {
        let plan = raw.with_predicates(choice);
        let [mem, file] = plan.required();
        assert_eq!(file, 32_351_559_095);
        assert_eq!(mem, m + 4_692_939 + 4096);
        let absent = || std::iter::from_fn(|| panic!("predicate admission touched a source"));
        for denied in [[mem - 1, file], [mem, file - 1]] {
            let mut target = temporary();
            let err =
                Relation::migrate_wire(absent(), absent(), &mut target, plan, denied).unwrap_err();
            assert_eq!(err.kind(), io::ErrorKind::Unsupported);
            assert_eq!(target.length().unwrap(), 0);
        }
    }
}
