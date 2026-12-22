use super::super::Queue;
use super::{Entry, bucket};
use crate::{ComponentOutcome as Stop, MemoryBudget, TermId};
use std::cell::Cell;
use std::panic::{AssertUnwindSafe, catch_unwind};

const ANCHOR: TermId = TermId(u64::MAX);

fn policy(bytes: u64, n: usize, work: u64) -> MemoryBudget {
    MemoryBudget::new(bytes)
        .with_accounting()
        .with_component_guard(n + 1, work, false)
        .with_component_linear_frontier()
}

fn same_bucket(n: usize, residue: usize) -> Vec<TermId> {
    (1u64..)
        .map(TermId)
        .filter(|&x| bucket(x, n) == residue)
        .take(n)
        .collect()
}

fn ingest(b: &MemoryBudget, ids: &[TermId], check: &dyn Fn()) -> Result<(), Stop> {
    let mut meter = b.component_attempt().unwrap();
    meter.add_vertex().unwrap();
    let mut q = Queue::new(b, check, ANCHOR);
    for &id in ids {
        if let Err(reason) = q.discover(id, &mut meter) {
            assert_eq!(q.pop(), None);
            assert_eq!(q.discover(ANCHOR, &mut meter), Err(reason));
            assert_eq!(b.used(), 0);
            meter.finish(reason);
            return Err(reason);
        }
    }
    for &id in ids {
        assert_eq!(q.pop(), Some(id));
    }
    assert_eq!(q.pop(), None);
    meter.finish(Stop::Empty);
    Ok(())
}

#[test]
fn fixed_payload_survives_all_tiers_and_irregular_first_grant() {
    assert_eq!(size_of::<Entry>(), 16);
    for n in [1usize, 2, 3, 8, 9, 10, 16, 17, 95, 129, 513, 4095] {
        let bytes = (16 * n) as u64;
        let b = policy(bytes, n, u64::MAX);
        let mut meter = b.component_attempt().unwrap();
        meter.add_vertex().unwrap();
        let mut q = Queue::new(&b, &|| {}, ANCHOR);
        let held = b.try_charge(bytes.saturating_sub(48)).unwrap();
        q.discover(TermId(1), &mut meter).unwrap();
        drop(held);
        assert_eq!(b.used(), bytes.min(48));
        for j in 1..=n {
            let id = TermId(j as u64);
            q.discover(id, &mut meter).unwrap();
            q.discover(id, &mut meter).unwrap();
            assert_eq!(q.pop(), Some(id));
            assert_eq!(q.pop(), None);
            assert!(b.used() <= bytes);
        }
        assert_eq!(b.used(), bytes);
        for j in (1..=n).rev() {
            q.discover(TermId(j as u64), &mut meter).unwrap();
        }
        q.discover(ANCHOR, &mut meter).unwrap();
        assert_eq!(q.pop(), None);
        assert_eq!(
            q.discover(TermId(n as u64 + 1), &mut meter),
            Err(Stop::VertexLimit)
        );
        assert_eq!(b.used(), 0);
        meter.finish(Stop::VertexLimit);
        let r = b.component_report().unwrap();
        assert_eq!((r.vertices, r.frontier_bytes), ((n + 1) as u64, bytes));
        assert!(5 * r.relinks < 12 * n as u64);
        assert!(r.migrations < 2 * n as u64);
    }
}

#[test]
fn adversarial_chains_charge_every_candidate_and_every_relink() {
    for r in 1..=8 {
        let n = 1u64 << r;
        for side in [0, n - 1] {
            let ids = same_bucket(n as usize, side as usize);
            let b = policy(16 * n, n as usize, u64::MAX);
            ingest(&b, &ids, &|| {}).unwrap();
            let a = b.component_report().unwrap();
            assert_eq!(a.candidates, n * (n - 1) / 2);
            if side == 0 {
                assert_eq!((a.relinks, a.migrations), (n - 1, 0));
            } else {
                assert_eq!(a.relinks, 2 * n - 2 - r);
                assert_eq!(a.migrations, a.relinks);
            }
            assert_eq!(a.work, 3 * n - 2 + a.candidates + a.relinks);
            assert_eq!(a.probes, a.work);
            assert_eq!(b.used(), 0);
        }
    }
}

#[test]
fn all_partial_splits_discard_the_private_state_before_fallback() {
    let ids = same_bucket(16, 0);
    let b = policy(256, 16, u64::MAX);
    ingest(&b, &ids, &|| {}).unwrap();
    let work = b.component_report().unwrap().work;
    for units in 0..work {
        let b = policy(256, 16, units);
        assert_eq!(ingest(&b, &ids, &|| {}), Err(Stop::WorkLimit));
        assert_eq!(b.component_report().unwrap().work, units);
        assert_eq!(b.used(), 0);
    }
    for bytes in 0..256 {
        let b = policy(bytes, 16, work);
        assert_eq!(ingest(&b, &ids, &|| {}), Err(Stop::Workspace));
        let a = b.report().unwrap();
        assert_eq!(a.refused_bytes, 16);
        assert_eq!(a.peak_reserved_bytes, bytes / 16 * 16);
        assert_eq!(b.used(), 0);
    }
}

#[test]
fn unwinding_in_the_middle_of_a_split_releases_every_segment() {
    let ids = same_bucket(16, 0);
    // Before insertion 9 the existing chain has eight entries. Stop
    // after several of its entries have been relinked in place.
    let base = policy(256, 16, u64::MAX);
    ingest(&base, &ids[..8], &|| {}).unwrap();
    let interrupt = base.component_report().unwrap().work + 1 + 8 + 1 + 1 + 4;
    let b = policy(256, 16, u64::MAX);
    let left = Cell::new(interrupt);
    let result = catch_unwind(AssertUnwindSafe(|| {
        ingest(&b, &ids, &|| {
            left.set(left.get() - 1);
            assert!(left.get() > 0, "synthetic interrupt");
        })
    }));
    assert!(result.is_err());
    let r = b.component_report().unwrap();
    assert_eq!(r.outcome, Stop::Aborted);
    assert_eq!(r.work, interrupt - 1);
    assert_eq!(r.vertices, 9);
    assert_eq!(b.used(), 0);
    assert_eq!(b.report().unwrap().unwound_bytes, 256);
}

#[test]
fn common_residue_probe_maxima_include_partial_phases() {
    // For 15 arrivals the worst common residue does not maximize
    // standalone relinks. At 384 it simultaneously maximizes migrations.
    for (n, residue, visits, moves, work) in [
        (15, 14, 23, 22, 171),
        (20, 19, 41, 23, 289),
        (384, 383, 885, 630, 75571),
    ] {
        let ids = same_bucket(n, residue);
        let b = policy(16 * n as u64, n, work);
        ingest(&b, &ids, &|| {}).unwrap();
        let r = b.component_report().unwrap();
        assert_eq!((r.relinks, r.migrations, r.work), (visits, moves, work));
        let b = policy(16 * n as u64, n, work - 1);
        assert_eq!(ingest(&b, &ids, &|| {}), Err(Stop::WorkLimit));
        assert_eq!(b.used(), 0);
    }
}
