use super::*;
use crate::{Interrupt, QueryErrorKind, catching_query_failure};

fn all_reachable() -> MemSnap {
    fixture(&[("a", "p", "b"), ("b", "p", "c"), ("c", "p", "a")])
}

#[test]
fn paid_pivot_trace_distinguishes_staged_rows_from_a_committed_bag() {
    let g = all_reachable();
    let reference = bag(&g, THREE, None, false);
    for ordinary in [MemoryBudget::spilling(1 << 22), budget(ChainMode::Masked)] {
        let (answer, lines) = crate::plan_trace::capture(|| bag(&g, THREE, Some(&ordinary), true));
        assert_eq!(answer, reference);
        assert!(lines.iter().all(|line| !line.contains("mode=paid-pivots")));
    }
    for (cap, outcome, committed) in [
        (26, ChainOutcome::RowLimit, 0),
        (27, ChainOutcome::Complete, 27),
    ] {
        let b = MemoryBudget::spilling(1 << 22)
            .with_accounting()
            .with_anchored_chain(ChainMode::PaidPivots, 1 << 26, cap);
        let (answer, lines) = crate::plan_trace::capture(|| bag(&g, THREE, Some(&b), true));
        assert_eq!(answer, reference);
        let r = counters(&b);
        assert_eq!((r.outcome, r.rows), (outcome, cap));
        let mut events = lines
            .iter()
            .filter(|line| line.contains("mode=paid-pivots"));
        let line = events.next().expect("missing metered chain trace");
        assert!(events.next().is_none());
        assert!(line.starts_with(&format!(
            "plan_trace strategy=anchored-chain patterns=0 in=1 out={committed} us="
        )));
        assert!(line.ends_with(&format!(
            " mode=paid-pivots outcome={outcome:?} work={} seeks={} probes={} seeds={} arrivals={} transfers={} staged_rows={cap}",
            r.work, r.seeks, r.probes, r.seeds, r.arrivals, r.transfers
        )));
    }
}

#[test]
fn paid_pivot_budget_reaches_the_buffered_json_path() {
    use crate::results::{JsonQuery, query_for_json};

    let g = all_reachable();
    let b = MemoryBudget::spilling(1 << 22)
        .with_accounting()
        .with_anchored_chain(ChainMode::PaidPivots, 1 << 26, 100_000);
    let options = Options {
        raw_ids: true,
        memory_budget: Some(&b),
        ..Default::default()
    };
    let (result, lines) =
        crate::plan_trace::capture(|| query_for_json(&g, &query(THREE), &options));
    let JsonQuery::Buffered(QueryResult::Ids(ids)) = result.unwrap() else {
        panic!("budgeted JSON must finish before streaming")
    };
    assert_eq!(ids.rows, 27);
    assert_eq!(counters(&b).outcome, ChainOutcome::Complete);
    assert!(
        lines
            .iter()
            .any(|s| s.contains("mode=paid-pivots outcome=Complete"))
    );
}

#[test]
fn no_prefix_escape_after_a_late_refusal() {
    let g = all_reachable();
    let reference = bag(&g, THREE, None, false);
    let rows = reference.1.len() as u64;
    assert_eq!(rows, 27);
    for mode in MODES {
        let successful = budget(mode);
        assert_eq!(bag(&g, THREE, Some(&successful), true), reference);
        let work = counters(&successful).work;
        for (limit, max_rows, expected) in [
            (0, rows, ChainOutcome::WorkLimit),
            (work - 1, rows, ChainOutcome::WorkLimit),
            (work, 0, ChainOutcome::RowLimit),
            (work, rows - 1, ChainOutcome::RowLimit),
            (work, rows, ChainOutcome::Complete),
        ] {
            let b = MemoryBudget::new(1 << 22)
                .with_accounting()
                .with_anchored_chain(mode, limit, max_rows);
            for raw in [false, true] {
                assert_eq!(bag(&g, THREE, Some(&b), raw), reference);
                let r = counters(&b);
                assert_eq!(r.outcome, expected);
                assert!(r.rows <= max_rows && r.work <= limit);
                if expected == ChainOutcome::RowLimit {
                    assert_eq!(r.rows, max_rows)
                }
                if expected == ChainOutcome::WorkLimit {
                    assert_eq!(r.work, limit)
                }
            }
        }
    }
}

fn attempt(g: &MemSnap, cap: u64, mode: ChainMode) -> (u64, ChainReport) {
    let b = MemoryBudget::new(cap)
        .with_accounting()
        .with_anchored_chain(mode, u64::MAX, u64::MAX);
    let scope = Scope {
        graph: g,
        budget: Some(&b),
        interrupt: None,
    };
    let mut meter = b.begin_chain(None).unwrap();
    let select = admission::select(THREE);
    let result = evaluate(&scope, Plan::compile(&select).unwrap(), &mut meter);
    let complete = meter.finish(result);
    drop(meter);
    let report = counters(&b);
    let ledger = b.report().unwrap();
    assert!(ledger.peak_reserved_bytes <= cap);
    if let Some(answer) = complete {
        assert_eq!(answer.len(), 27);
        assert_eq!(ledger.refusals, 0);
        assert_eq!(report.outcome, ChainOutcome::Complete);
    } else {
        assert_eq!(ledger.refusals, 1);
        assert_eq!(report.outcome, ChainOutcome::Workspace);
    }
    (ledger.peak_reserved_bytes, report)
}

#[test]
fn peak_includes_replacement_overlap_and_each_lower_cap_rolls_back() {
    let g = all_reachable();
    for mode in MODES {
        let (peak, expected) = attempt(&g, u64::MAX, mode);
        assert_eq!(expected.outcome, ChainOutcome::Complete);
        assert_eq!(attempt(&g, peak, mode), (peak, expected));
        for cap in 0..peak {
            let (_, decline) = attempt(&g, cap, mode);
            assert_eq!(decline.outcome, ChainOutcome::Workspace);
            if cap + 1 == peak {
                assert!(decline.rows > 0)
            }
        }
    }
}

#[test]
fn repeated_arrivals_preserve_only_fresh_source_bits_and_check_weight_overflow() {
    let g = all_reachable();
    let b = budget(ChainMode::Masked);
    let scope = Scope {
        graph: &g,
        budget: Some(&b),
        interrupt: None,
    };
    let mut meter = b.begin_chain(None).unwrap();
    let mut wave = Wave::new(&scope);
    let id = TermId(u64::MAX);
    for _ in 0..2 {
        wave.restart(ChainMode::Masked).unwrap();
        wave.arrive(id, 0x8000_0000, &mut meter).unwrap();
        wave.arrive(id, 0xc000_0000, &mut meter).unwrap();
        assert_eq!(wave.pop(), Some((id, 0, 0xc000_0000)));
        wave.arrive(id, u32::MAX, &mut meter).unwrap();
        assert_eq!(wave.pop(), Some((id, 0, 0x3fff_ffff)));
        wave.arrive(id, u32::MAX, &mut meter).unwrap();
        assert_eq!(wave.pop(), None);
    }
    wave.add(id, None, u64::MAX, &mut meter).unwrap();
    let failed = wave.add(id, Some(0), 1, &mut meter);
    assert_eq!(failed, Err(ChainOutcome::Overflow));
    assert!(meter.finish(failed).is_none());
    drop(wave);
    drop(meter);
    assert_eq!(counters(&b).outcome, ChainOutcome::Overflow);
}

struct Script<'a> {
    stop: Option<&'a Interrupt>,
    answers: std::vec::IntoIter<Result<Option<TermId>, StorageError>>,
}
impl Probe for Script<'_> {
    fn count(&mut self, _: &[TermId]) -> Result<u64, StorageError> {
        unreachable!()
    }
    fn seek(&mut self, _: &[TermId], _: TermId) -> Result<Option<TermId>, StorageError> {
        if let Some(stop) = self.stop.take() {
            stop.cancel()
        }
        self.answers.next().expect("unexpected extra seek")
    }
}

#[test]
fn cancellation_and_corrupt_postings_abort_even_after_staging() {
    for (end, expected) in [
        (Ok(None), QueryErrorKind::Cancelled),
        (Err(StorageError::other("I/O")), QueryErrorKind::Storage),
        (Ok(Some(TermId(1))), QueryErrorKind::Storage),
        (Ok(Some(UNBOUND)), QueryErrorKind::Storage),
    ] {
        let stop = Interrupt::new();
        let b = budget(ChainMode::Masked);
        let g = all_reachable();
        let result = catching_query_failure(|| {
            let scope = Scope {
                graph: &g,
                budget: Some(&b),
                interrupt: Some(&stop),
            };
            let mut meter = b.begin_chain(Some(&stop)).unwrap();
            let mut out = Output {
                ids: scope.list(size_of::<TermId>() as u64),
                columns: Columns::Last,
            };
            let mut index = Script {
                stop: (expected == QueryErrorKind::Cancelled).then_some(&stop),
                answers: vec![Ok(Some(TermId(2))), end].into_iter(),
            };
            let staged = neighbors(
                &mut index,
                [TermId(3), TermId(4)],
                &mut meter,
                |target, m| out.emit(Seed(TermId(4), 1), target, m),
            );
            Ok(meter.finish(staged))
        });
        assert_eq!(result.unwrap_err().kind, expected);
        let r = counters(&b);
        assert_eq!((r.outcome, r.rows), (ChainOutcome::Aborted, 1));
        assert_eq!(bag(&g, THREE, Some(&b), true).1.len(), 27);
        assert_eq!(counters(&b).outcome, ChainOutcome::Complete);
    }
}

#[test]
fn final_valid_id_ends_the_scan_without_wrapping() {
    let b = budget(ChainMode::Masked);
    let mut index = Script {
        stop: None,
        answers: vec![Ok(Some(TermId(u64::MAX)))].into_iter(),
    };
    let mut meter = b.begin_chain(None).unwrap();
    let mut seen = None;
    neighbors(&mut index, [TermId(1), TermId(2)], &mut meter, |v, _| {
        seen = Some(v);
        Ok(())
    })
    .unwrap();
    assert_eq!(seen, Some(TermId(u64::MAX)));
}

#[test]
fn barrier_preserves_early_arrivals_for_the_following_layer() {
    let b = budget(ChainMode::Layered);
    let g = all_reachable();
    let scope = Scope {
        graph: &g,
        budget: Some(&b),
        interrupt: None,
    };
    let mut meter = b.begin_chain(None).unwrap();
    let mut wave = Wave::new(&scope);
    for _ in 0..2 {
        wave.restart(ChainMode::Layered).unwrap();
        let [a, b, c] = [TermId(1), TermId(2), TermId(3)];
        wave.arrive(a, 1, &mut meter).unwrap();
        wave.arrive(b, 2, &mut meter).unwrap();
        assert_eq!(wave.pop(), Some((a, 0, 1)));
        wave.arrive(b, 1, &mut meter).unwrap();
        wave.arrive(c, 1, &mut meter).unwrap();
        assert_eq!(wave.pop(), Some((b, 1, 2)));
        wave.arrive(a, 2, &mut meter).unwrap();
        assert_eq!(wave.pop(), Some((c, 2, 1)));
        assert_eq!(wave.pop(), Some((b, 1, 1)));
        assert_eq!(wave.pop(), Some((a, 0, 2)));
        wave.arrive(c, 2, &mut meter).unwrap();
        assert_eq!(wave.pop(), Some((c, 2, 2)));
        assert_eq!(wave.pop(), None);
    }
}

#[test]
fn every_mid_matrix_refusal_releases_all_cells_and_allows_fallback() {
    let g = all_reachable();
    let reference = bag(&g, THREE, None, false);
    for mode in [
        ChainMode::ClosedFifo,
        ChainMode::ClosedLayered,
        ChainMode::PaidFifo,
        ChainMode::PaidHeads,
        ChainMode::PaidReturns,
        ChainMode::PaidPivots,
    ] {
        let marker = budget(mode);
        assert_eq!(bag(&g, THREE, Some(&marker), true), reference);
        let complete = counters(&marker);
        if mode.sparse() {
            assert_eq!(complete.head_matrices + complete.return_matrices, 2);
        } else {
            assert!(complete.alias_work >= 2 * (3 + 9 + 3));
        }
        let mut seen = 0;
        for max_work in 0..complete.work {
            let b = MemoryBudget::new(1 << 22)
                .with_accounting()
                .with_anchored_chain(mode, max_work, u64::MAX);
            assert_eq!(bag(&g, THREE, Some(&b), true), reference);
            let failure = counters(&b);
            assert_eq!(
                (failure.outcome, failure.work),
                (ChainOutcome::WorkLimit, max_work)
            );
            if (3..12).contains(&failure.alias_work) {
                seen |= 1 << (failure.alias_work - 3);
            }
        }
        assert_eq!(seen, 0x1ff);
    }
}
