use super::*;

/// Preordered test relation with one physical ordering. Include zero and
/// MAX even though a native dictionary never emits zero.
struct Run(Vec<Triple>);
impl Relation for Run {
    fn range(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        for &row in &self.0 {
            work.decoded += 1;
            let key = order.map(|i| row[i]);
            if key.starts_with(prefix)
                && key.get(prefix.len()).is_none_or(|&x| x >= lo)
                && !emit(row)
            {
                break;
            }
        }
    }
    fn cardinality(&self, _: Order, _: &[u64], _: &mut Work) -> u64 {
        unreachable!()
    }
    fn first(&self, _: Order, _: &[u64], _: u64, _: &mut Work) -> Option<Triple> {
        unreachable!()
    }
}

fn scans(keys: &[Triple], prefix: &[u64], from: u64) {
    let n = prefix.len();
    let expected: Vec<_> = keys
        .iter()
        .filter(|key| key.starts_with(prefix) && key.get(n).is_none_or(|&v| v >= from))
        .map(|r| r.map(TermId))
        .collect();
    let prefix: Vec<_> = prefix.iter().copied().map(TermId).collect();
    for p in Perm::ALL {
        let source = Run(keys
            .iter()
            .map(|key| {
                let mut row = [0; 3];
                for (i, v) in p.order().into_iter().zip(*key) {
                    row[i] = v;
                }
                row
            })
            .collect());
        let meter = Meter::default();
        let read = Read {
            source: &source,
            meter: Some(&meter),
            rows: keys.len() as u64,
            order: p,
        };
        let mut out = Vec::new();
        for batch in read.scan(&prefix, TermId(from)) {
            let batch = batch.unwrap();
            assert!((1..=PAGE).contains(&batch.len()));
            out.extend((0..batch.len()).map(|i| batch.cols.each_ref().map(|column| column[i])));
        }
        assert_eq!(out, expected);
        let stats = meter.totals();
        assert_eq!(stats.malformed, 0);
        assert_eq!(stats.batched, out.len() as u64);
        assert_eq!(stats.streamed, stats.batched);
        assert_eq!(stats.pages, stats.batched.div_ceil(PAGE as u64));
        assert!(stats.visits <= 1 + stats.pages * 3);
        assert_eq!(stats.resumes, stats.visits - 1);
        assert!(stats.traffic.decoded >= stats.streamed);
    }
}

#[test]
fn paged_successors_keep_bounds_and_exhaust_all_carries() {
    let m = u64::MAX;
    let mut keys = vec![[0, 0, 0], [1, 0, 0]];
    for first in [2, 4, m] {
        for second in [3, 7, m] {
            keys.extend((0..PAGE - 1).map(|j| [first, second, j as u64]));
            keys.push([first, second, m]);
        }
    }
    for (prefix, lo) in [
        (&[][..], 0),
        (&[], 2),
        (&[], m),
        (&[1], 0),
        (&[2], 4),
        (&[4], 7),
        (&[4], m),
        (&[2, 3], 3),
        (&[2, 3], m),
        (&[m, m], 0),
        (&[m, m], m),
        (&[m, m, m], m),
        (&[3], 0),
        (&[m, m, m - 1], 0),
    ] {
        scans(&keys, prefix, lo);
    }
}

#[test]
fn overflowing_keys_and_middle_of_tied_prefixes() {
    for n in [0, 1, PAGE - 1, PAGE, PAGE + 1, 2 * PAGE, 2 * PAGE + 1] {
        let keys: Vec<_> = (0..n).map(|i| [u64::MAX, u64::MAX, i as u64]).collect();
        scans(&keys, &[u64::MAX, u64::MAX], 0);
        scans(&keys, &[], u64::MAX);
    }
}

#[test]
fn duplicate_ordered_rows_are_an_error_and_stop_the_iterator() {
    let source = Run(vec![[1; 3], [1; 3], [2; 3]]);
    let meter = Meter::default();
    let probe = Read {
        source: &source,
        meter: Some(&meter),
        rows: 3,
        order: Perm::Spo,
    };
    let mut rows = probe.scan(&[], TermId(0));
    assert!(rows.next().unwrap().is_err());
    assert!(rows.next().is_none());
    assert_eq!(meter.totals().malformed, 1);
    assert_eq!(meter.totals().batched, 0);
    assert!(
        probe
            .scan(&[TermId(1); 4], TermId(0))
            .next()
            .unwrap()
            .is_err()
    );
}

#[test]
fn observer_unwind_preserves_completed_stream_work() {
    let source = Run(vec![[1; 3], [1, 1, 2], [1, 1, 3]]);
    let meter = Meter::default();
    let read = Read {
        source: &source,
        meter: Some(&meter),
        rows: 3,
        order: Perm::Spo,
    };
    let interrupted = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        read.tail(&[TermId(1); 2], &mut |id| {
            if id.0 == 2 {
                std::panic::resume_unwind(Box::new(()));
            }
        })
    }));
    assert!(interrupted.is_err());
    assert_eq!(meter.totals().streamed, 2);
    assert_eq!(meter.totals().traffic.decoded, 2);
    assert_eq!(meter.totals().malformed, 0);
}
