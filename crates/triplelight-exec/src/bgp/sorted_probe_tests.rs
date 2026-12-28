use super::*;
use std::sync::atomic::{AtomicUsize, Ordering as AtomicOrdering};
use crate::storage::{Dictionary, StorageError};
use triplelight_rdf::{Term, TermRef};

/// Triples in every key order, scanned from sorted arrays: just enough of a store for `extend` (and for the
/// path tests in `path/mod.rs`).
pub(crate) struct Triples { scans: AtomicUsize, by_perm: Vec<(Perm, Vec<[TermId; 3]>)> }
impl Triples {
    pub(crate) fn new(t: &[[u64; 3]]) -> Self {
        let by_perm = Perm::ALL.into_iter().map(|perm| {
            let o = perm.order();
            let mut rows: Vec<[TermId; 3]> = t.iter().map(|x| o.map(|i| TermId(x[i]))).collect();
            rows.sort();
            rows.dedup();
            (perm, rows)
        }).collect();
        Self { scans: AtomicUsize::new(0), by_perm }
    }
    fn matching(&self, perm: Perm, prefix: &[TermId]) -> Vec<[TermId; 3]> {
        let rows = &self.by_perm.iter().find(|(p, _)| *p == perm).unwrap().1;
        let k = prefix.len();
        let lo = rows.partition_point(|r| &r[..k] < prefix);
        let hi = rows.partition_point(|r| &r[..k] <= prefix);
        rows[lo..hi].to_vec()
    }
}
impl Dictionary for Triples {
    fn lookup(&self, _: &Term) -> Result<Option<TermId>, StorageError> { Ok(None) }
    fn resolve(&self, _: TermId) -> Result<Term, StorageError> { Err(StorageError::other("encoded-only fixture")) }
    fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> { Err(StorageError::other("encoded-only fixture")) }
}
impl Snapshot for Triples {
    fn scan<'b>(&'b self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> {
        self.scans.fetch_add(1, AtomicOrdering::Relaxed);
        let mut b = TripleBatch::default();
        for r in self.matching(perm, prefix) {
            for (i, id) in r.into_iter().enumerate() { b.cols[i].push(id) }
        }
        Box::new(std::iter::once(Ok(b)))
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> { Ok(self.matching(perm, prefix).len() as u64) }
    fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
        Ok(self.matching(perm, prefix).into_iter().map(|r| r[prefix.len()]).find(|id| *id >= target))
    }
}

#[test]
fn sorted_probe_output_is_identical_and_in_input_order() {
    let mut rng = 0x2545_f491_4f6c_dd1du64;
    let mut next = |m: u64| {
        rng ^= rng << 13;
        rng ^= rng >> 7;
        rng ^= rng << 17;
        rng % m
    };
    // Subjects 1..=300 with predicates 1000..=1002; objects 1..=400, so many objects are subjects too.
    let mut t = Vec::new();
    for s in 1..=300u64 {
        for _ in 0..1 + next(4) { t.push([s, 1000 + next(3), 1 + next(400)]) }
    }
    let snap = Triples::new(&t);
    let w = 3;
    let n = SORTED_PROBE_MIN_ROWS + 3000;
    // ?0 bound (duplicates; some keys without matches), ?1 unbound, ?2 sometimes bound (a repeated-variable
    // check against the index value), sometimes UNBOUND.
    let mut rows = Vec::with_capacity(n * w);
    for _ in 0..n {
        rows.push(TermId(1 + next(350)));
        rows.push(UNBOUND);
        rows.push(if next(3) == 0 { TermId(1 + next(400)) } else { UNBOUND });
    }
    rows[2] = UNBOUND; // the first row decides the key: only ?0 bound
    rows[w] = rows[0]; // a duplicate key next to it
    let on = Bgp { snap: &snap, w, ranges: None, sorted_probe: true, interrupt: None, budget: None };
    let off = Bgp { snap: &snap, w, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    let patterns = [
        [Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(1)], // key as subject
        [Slot::Var(1), Slot::Const(Some(TermId(1001))), Slot::Var(0)], // key as object
        [Slot::Var(0), Slot::Var(1), Slot::Var(2)],                    // ?2 bound in some rows only
        [Slot::Var(0), Slot::Const(Some(TermId(1002))), Slot::Var(0)], // repeated key variable
    ];
    for pat in &patterns {
        let sorted = on.extend_sorted(pat, &rows).expect("unsorted input with a single bound key");
        assert_eq!(sorted, off.extend_seq(pat, &rows), "{pat:?}");
        assert_eq!(on.extend(pat, &rows), off.extend(pat, &rows), "{pat:?}");
    }
    // Not taken: an UNBOUND key in some row, two bound key variables, input already in key order, or off.
    let mut holes = rows.clone();
    holes[w * 5] = UNBOUND;
    assert!(on.extend_sorted(&patterns[0], &holes).is_none());
    assert_eq!(on.extend(&patterns[0], &holes), off.extend(&patterns[0], &holes));
    let mut both = rows.clone();
    both[2] = TermId(7); // first row binds ?2 too
    assert!(on.extend_sorted(&patterns[2], &both).is_none());
    let mut in_order: Vec<TermId> = Vec::with_capacity(rows.len());
    let mut keyed: Vec<&[TermId]> = rows.chunks_exact(w).collect();
    keyed.sort_by_key(|r| r[0]);
    for r in keyed { in_order.extend_from_slice(r) }
    assert!(on.extend_sorted(&patterns[0], &in_order).is_none());
    assert!(off.extend_sorted(&patterns[0], &rows).is_none());
    // Below the threshold.
    assert!(on.extend_sorted(&patterns[0], &rows[..w * (SORTED_PROBE_MIN_ROWS - 1)]).is_none());
}

#[test]
fn cursor_keeps_ordered_runs_and_defers_late_disorder_to_sort() {
    let mut triples = Vec::new();
    for key in 1..=250 {
        if key % 5 != 0 { triples.push([key, 999, 251 - key]) }
        if key % 3 == 0 { triples.push([key, 999, key]) }
    }
    let snap = Triples::new(&triples);
    let bgp = Bgp { snap: &snap, w: 3, ranges: None, sorted_probe: true, interrupt: None, budget: None };
    let n = SORTED_PROBE_MIN_ROWS;
    let mut rows = Vec::new();
    for i in 0..n {
        rows.extend([TermId((i % 512 / 2 + 1) as u64), UNBOUND, TermId((i + 1) as u64)]);
    }
    for (s, o) in [(0, 1), (1, 0)] {
        let pat = [Slot::Var(s), Slot::Const(Some(TermId(999))), Slot::Var(o)];
        let direct = bgp.extend_pairs(&pat, &rows).expect("long runs with duplicate keys");
        assert_eq!(direct, bgp.extend_seq(&pat, &rows));
        let mut scattered = rows.clone();
        for i in (n / 2)..n { scattered[i * 3] = TermId((256 - i % 256) as u64) }
        assert!(bgp.extend_pairs(&pat, &scattered).is_none());
        let sorted = bgp.extend_sorted(&pat, &scattered).expect("many restarts in the second half");
        assert_eq!(sorted, bgp.extend_seq(&pat, &scattered));
        let mut mixed = rows.clone();
        mixed[(n - 1) * 3 + 1] = TermId(5);
        assert!(bgp.extend_pairs(&pat, &mixed).is_none());
    }
}

// A cancelled merge must not open a positioned stream. Triples inherits
// scan_from_by_scan, which calls scan eagerly, even before the first pull.
// POS is a negative control because subject pruning only applies to PSO.
#[test]
fn cancelled_merge_does_not_open_either_positioned_order() {
    let rows: Vec<_> = (1..=MERGE_MIN_ROWS as u64)
        .flat_map(|k| [TermId(k), UNBOUND])
        .collect();
    for pat in [
        [Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(1)],
        [Slot::Var(1), Slot::Const(Some(TermId(1000))), Slot::Var(0)],
    ] {
        let snap = Triples::new(&[[1, 1000, 10]]);
        let stop = crate::Interrupt::new();
        let bgp = Bgp {
            snap: &snap, w: 2, ranges: None, sorted_probe: false,
            interrupt: Some(&stop), budget: None,
        };
        assert_eq!(bgp.extend_merge(&pat, &rows).unwrap().len(), 2);
        assert_eq!(snap.scans.swap(0, AtomicOrdering::Relaxed), 1);
        stop.cancel();
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            bgp.extend_merge(&pat, &rows)
        }));
        assert!(result.unwrap_err().is::<crate::Interrupted>());
        assert_eq!(snap.scans.load(AtomicOrdering::Relaxed), 0);
    }
}

/// The merge join over key-sorted rows equals the probe join row for row: duplicate keys, keys without matches,
/// keys past the last index key, morsel boundaries inside a key's run, the key as subject or as object.
#[test]
fn merge_join_matches_probes_in_order() {
    let mut t = Vec::new();
    for s in 1..=400u64 {
        for j in 0..(s % 5) { t.push([s, 1000, 1 + (s * 7 + j * 13) % 500]) }
        if s % 3 == 0 { t.push([1 + (s * 11) % 450, 1001, s]) }
    }
    let snap = Triples::new(&t);
    let w = 3;
    let mut keys: Vec<u64> = (0..MERGE_MORSEL as u64 * 2 + 777).map(|i| 1 + (i * 2654435761) % 470).collect();
    keys.sort_unstable();
    let rows: Vec<TermId> = keys.iter().flat_map(|&k| [TermId(k), UNBOUND, TermId(9)]).collect();
    let b = Bgp { snap: &snap, w, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    for pat in [
        [Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(1)],
        [Slot::Var(1), Slot::Const(Some(TermId(1001))), Slot::Var(0)],
    ] {
        let merged = b.extend_merge(&pat, &rows).expect("sorted keys, dense enough");
        assert_eq!(merged, b.extend_seq(&pat, &rows), "{pat:?}");
    }
    // Not taken: unsorted keys, or the free variable already bound.
    let mut unsorted = rows.clone();
    unsorted.swap(0, w * 100);
    assert!(b.extend_merge(&[Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(1)], &unsorted).is_none());
    assert!(b.extend_merge(&[Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(2)], &rows).is_none());
}

#[test]
fn hash_join_matches_probes_in_order() {
    let mut t = Vec::new();
    for s in 1..=3000u64 {
        for j in 0..(s % 5) { t.push([s, 1000, 1 + (s * 7 + j * 13) % 500]) }
    }
    let snap = Triples::new(&t);
    let w = 2;
    let pat = [Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(1)];
    // Whole-range hash join: total <= 2 * n_rows.
    let many: Vec<TermId> = (0..4000u64).flat_map(|i| [TermId(1 + (i * 2654435761) % 3200), UNBOUND]).collect();
    let b = Bgp { snap: &snap, w, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    assert_eq!(b.extend_hash(&pat, &many).expect("whole-range hash"), b.extend_seq(&pat, &many));
    // Semi-join hash path: total > 2 * n_rows, ranges is Some.
    let fewer: Vec<TermId> = (0..1200u64).flat_map(|i| [TermId(1 + (i * 2654435761) % 3200), UNBOUND]).collect();
    let empty_ranges = Ranges::new();
    let b_semi = Bgp { snap: &snap, w, ranges: Some(&empty_ranges), sorted_probe: false, interrupt: None, budget: None };
    assert_eq!(b_semi.extend_hash(&pat, &fewer).expect("semi-join hash"), b_semi.extend_seq(&pat, &fewer));
}

/// Stateful cursor probe over `Triples` that remembers its last row index and counts probe calls,
/// mirroring `DiskIndex::Cursor` to verify stateful-cursor leapfrog correctness.
struct CountingSnap {
    profiles: AtomicUsize,
    inner: Triples,
    probe_seeks: std::sync::atomic::AtomicUsize,
    stateless_seeks: std::sync::atomic::AtomicUsize,
}
/// Stateful test cursors avoid copying a complete high-degree posting
/// for each continuation in reachability and other probe benchmarks.
pub(crate) fn indexed(t: &[[u64; 3]]) -> impl Snapshot {
    CountingSnap::new(t)
}

impl CountingSnap {
    fn new(t: &[[u64; 3]]) -> Self {
        Self {
            profiles: AtomicUsize::new(0),
            inner: Triples::new(t),
            probe_seeks: std::sync::atomic::AtomicUsize::new(0),
            stateless_seeks: std::sync::atomic::AtomicUsize::new(0),
        }
    }
}
struct CursorProbe<'a> {
    rows: &'a [[TermId; 3]],
    pos: usize,
    seeks: &'a std::sync::atomic::AtomicUsize,
}
impl Probe for CursorProbe<'_> {
    fn count(&mut self, prefix: &[TermId]) -> Result<u64, StorageError> {
        let k = prefix.len();
        let lo = self.rows.partition_point(|r| &r[..k] < prefix);
        let hi = self.rows.partition_point(|r| &r[..k] <= prefix);
        Ok((hi - lo) as u64)
    }
    fn seek(&mut self, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
        self.seeks.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        let k = prefix.len();
        let mut key = [TermId(0); 3];
        key[..k].copy_from_slice(prefix);
        key[k] = target;
        // Search forward from `self.pos` when the cursor is at or before `key`.
        let start = if self.pos < self.rows.len() && self.rows[self.pos][..=k] <= key[..=k] {
            self.pos
        } else {
            0
        };
        let idx = start + self.rows[start..].partition_point(|r| r[..=k] < key[..=k]);
        self.pos = idx;
        Ok(self.rows.get(idx).filter(|r| &r[..k] == prefix).map(|r| r[k]))
    }
}
impl Dictionary for CountingSnap {
    fn lookup(&self, t: &Term) -> Result<Option<TermId>, StorageError> { self.inner.lookup(t) }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> { self.inner.resolve(id) }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> { self.inner.with_term(id, f) }
}
impl Snapshot for CountingSnap {
    fn prefix_profile(&self, _: Perm, _: &[TermId]) -> Option<crate::storage::PrefixProfile> {
        self.profiles.fetch_add(1, AtomicOrdering::Relaxed);
        None
    }
    fn scan<'b>(&'b self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> {
        self.inner.scan(perm, prefix)
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> { self.inner.count(perm, prefix) }
    fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
        self.stateless_seeks.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        self.inner.seek(perm, prefix, target)
    }
    fn probe(&self, perm: Perm) -> Box<dyn Probe + '_> {
        let rows = &self.inner.by_perm.iter().find(|(p, _)| *p == perm).unwrap().1;
        Box::new(CursorProbe { rows, pos: 0, seeks: &self.probe_seeks })
    }
}

#[test]
fn profiles_only_for_priced_or_logged_intersections() {
    const CHILD: &str = "TL_TEST_INTERSECTION_PROFILES";
    if let Ok(policy) = std::env::var(CHILD) {
        let logged = std::env::var_os("TL_REPR_LOG").is_some();
        let snap = CountingSnap::new(&[]);
        let lists = [(Perm::Pos, [TermId(1), TermId(2)]); 9];
        for n in [1, 2, 8, 9] {
            let result = planned_intersection(&snap, &lists[..n], &[], &|| {}, None).unwrap();
            assert!(result.is_none());
            let priced = policy == "auto" && (2..=8).contains(&n);
            let requests = snap.profiles.swap(0, AtomicOrdering::Relaxed);
            let expected = if priced || (logged && policy != "inherit") { n } else { 0 };
            assert_eq!(requests, expected, "{policy} arms={n} logged={logged}");
        }
        return;
    }
    // Each child gets a fresh process-wide policy and log.
    for policy in ["inherit", "cursor", "packed", "auto"] {
        for logged in [false, true] {
            let mut cmd = std::process::Command::new(std::env::current_exe().unwrap());
            cmd.args(["--exact", "bgp::sorted_probe_tests::profiles_only_for_priced_or_logged_intersections"])
                .env_remove("TL_REPR_INTERSECT")
                .env_remove("TL_REPR_LOG")
                .env(CHILD, policy);
            if policy != "inherit" {
                cmd.env("TL_REPR_INTERSECT", policy);
            }
            if logged {
                cmd.env("TL_REPR_LOG", if cfg!(windows) { "NUL" } else { "/dev/null" });
            }
            let output = cmd.output().unwrap();
            assert!(output.status.success(), "{policy} logged={logged}: {output:?}");
            assert!(String::from_utf8_lossy(&output.stdout).contains("1 passed"), "{output:?}");
        }
    }
}

#[test]
fn member_cursor_reuses_gaps_and_restarts_after_backward_keys() {
    let mut triples: Vec<_> = (1..=5000u64)
        .flat_map(|i| [[3 * i, 1000, 17], [17, 1001, 3 * i]])
        .collect();
    // Only the subject list has a successor beyond the last regular key.
    triples.push([u64::MAX, 1000, 17]);
    let snap = CountingSnap::new(&triples);
    let bgp = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: true, interrupt: None, budget: None };
    let keys = [1, 2, 3, 2, 1, 3, 4, 5, 6, 5, 4, 6, 99_999, u64::MAX, 80_000, 9];
    let n = 3 * MORSEL + 33;
    let rows: Vec<_> = (0..n).flat_map(|i| [TermId(keys[i % keys.len()]), TermId(i as u64 + 1)]).collect();
    for pat in [
        [Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Const(Some(TermId(17)))],
        [Slot::Const(Some(TermId(17))), Slot::Const(Some(TermId(1001))), Slot::Var(0)],
    ] {
        let expected = bgp.extend_seq(&pat, &rows);
        snap.probe_seeks.store(0, std::sync::atomic::Ordering::Relaxed);
        let (out, access) = bgp.extend_via(&pat, &rows);
        assert_eq!(access, "member-cursor");
        assert_eq!(out, expected);
        assert!(snap.probe_seeks.load(std::sync::atomic::Ordering::Relaxed) < n / 2);

        let mut partial = rows.clone();
        partial[10] = UNBOUND;
        assert!(bgp.extend_member_cursor(&pat, &partial).is_none());
        assert_eq!(bgp.extend(&pat, &partial), bgp.extend_seq(&pat, &partial));
    }
}

fn sorted_rows(flat: &[TermId], w: usize) -> Vec<Vec<TermId>> {
    let mut out: Vec<Vec<TermId>> = flat.chunks_exact(w).map(|r| r.to_vec()).collect();
    out.sort();
    out
}

#[test]
fn stateful_leapfrog_matches_greedy_on_triangles_multiway_and_empty() {
    let mut t = Vec::new();
    // Directed graph with triangles across >= 80 vertices (exercises parallel level-0 path).
    let edge = 1000u64;
    for u in 1..=90u64 {
        t.push([u, edge, u + 1]);
        if u + 2 <= 91 { t.push([u, edge, u + 2]); }
        if u % 3 == 0 && u + 3 <= 91 { t.push([u, edge, u + 3]); }
        // Extra unary/type-check predicates for multi-way intersection (>2 and >8 iterators).
        t.push([u, 2000, 9999]); // all 90
        if u % 2 == 0 { t.push([u, 2001, 9999]); }
        if u % 3 == 0 { t.push([u, 2002, 9999]); }
        if u % 5 == 0 { t.push([u, 2003, 9999]); }
        for p in 2004..=2010 {
            if u <= 60 { t.push([u, p, 9999]); }
        }
    }
    let snap = CountingSnap::new(&t);
    let mut noop = |_: &mut Vec<TermId>, _: &HashSet<usize>| {};

    // 1. Triangles (?0 edge ?1), (?1 edge ?2), (?0 edge ?2).
    let tri = [
        [Slot::Var(0), Slot::Const(Some(TermId(edge))), Slot::Var(1)],
        [Slot::Var(1), Slot::Const(Some(TermId(edge))), Slot::Var(2)],
        [Slot::Var(0), Slot::Const(Some(TermId(edge))), Slot::Var(2)],
    ];
    let bgp3 = Bgp { snap: &snap, w: 3, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    let lf = bgp3.leapfrog(&tri, &[UNBOUND; 3], None);
    let greedy = bgp3.eval_greedy(&tri, &[], vec![UNBOUND; 3], &mut noop, None);
    assert_eq!(sorted_rows(&lf, 3), sorted_rows(&greedy, 3));
    assert!(!lf.is_empty());
    assert_eq!(bgp3.count_leapfrog(&tri, None), (lf.len() / 3) as u64);
    assert!(snap.probe_seeks.load(std::sync::atomic::Ordering::Relaxed) > 0, "must use stateful Probe::seek");
    assert_eq!(snap.stateless_seeks.load(std::sync::atomic::Ordering::Relaxed), 0, "must not fall back to stateless Snapshot::seek");

    // 2. Multi-way intersection (>2 iterators and >8 iterators to test inline + heap spill + cardinality ordering).
    let multi: Vec<[Slot; 3]> = (2000..=2010)
        .map(|p| [Slot::Var(0), Slot::Const(Some(TermId(p))), Slot::Const(Some(TermId(9999)))])
        .chain([
            [Slot::Var(0), Slot::Const(Some(TermId(edge))), Slot::Var(1)],
            [Slot::Var(1), Slot::Const(Some(TermId(edge))), Slot::Var(2)],
            [Slot::Var(0), Slot::Const(Some(TermId(edge))), Slot::Var(2)],
        ])
        .collect();
    let lf_m = bgp3.leapfrog(&multi, &[UNBOUND; 3], Some(vec![0, 1, 2]));
    let greedy_m = bgp3.eval_greedy(&multi, &[], vec![UNBOUND; 3], &mut noop, None);
    assert_eq!(sorted_rows(&lf_m, 3), sorted_rows(&greedy_m, 3));
    assert!(!lf_m.is_empty());
    assert_eq!(bgp3.count_leapfrog(&multi, Some(vec![0, 1, 2])), (lf_m.len() / 3) as u64);

    // 3. Empty results (disjoint intersection at level 0, empty at deeper level, and absent constant prefix).
    let empty_l0 = [
        [Slot::Var(0), Slot::Const(Some(TermId(2001))), Slot::Const(Some(TermId(9999)))],
        [Slot::Var(0), Slot::Const(Some(TermId(edge))), Slot::Const(Some(TermId(91)))], // only 88, 89, 90 -> 88, 90 even
        [Slot::Var(0), Slot::Const(Some(TermId(2004))), Slot::Const(Some(TermId(9999)))], // <= 60 -> disjoint with {88, 90}
    ];
    let bgp1 = Bgp { snap: &snap, w: 1, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    assert!(bgp1.leapfrog(&empty_l0, &[UNBOUND], None).is_empty());
    assert_eq!(bgp1.count_leapfrog(&empty_l0, None), 0);

    let absent = [
        [Slot::Var(0), Slot::Const(Some(TermId(99999))), Slot::Var(1)],
        [Slot::Var(1), Slot::Const(Some(TermId(edge))), Slot::Var(0)],
    ];
    let bgp2 = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    assert!(bgp2.leapfrog(&absent, &[UNBOUND; 2], None).is_empty());
    assert_eq!(bgp2.count_leapfrog(&absent, None), 0);
}

#[test]
fn leapfrog_parallel_level0_small_list_and_multiway_match_greedy() {
    // LUBM Q9-shaped triangle (> LF_PAR_MIN students): exercises level-0 scan, coarse parallel chunks,
    // constant-prefix count reuse, and small-list probing at depth 1 (card 1) and final depth 2 (card 2).
    let (n_students, n_faculty, n_courses) = (LF_PAR_MIN as u64 + 1000, 200u64, 400u64);
    let mut t = Vec::new();
    for f in 1..=n_faculty {
        let fid = 100_000 + f;
        t.extend([[fid, 10, 101], [fid, 12, 200_000 + f * 2 - 1], [fid, 12, 200_000 + f * 2]]);
    }
    for c in 1..=n_courses { t.push([200_000 + c, 10, 102]) }
    for s in 1..=n_students {
        let (sid, f) = (1000 + s, 1 + (s % n_faculty));
        let (c1, c2) = (200_000 + f * 2 - 1, 200_000 + f * 2);
        if s % 17 != 0 { t.push([sid, 10, 100]) }
        t.push([sid, 11, 100_000 + f]);
        let (a, b) = match s % 3 {
            0 => (c1, c2),
            1 => (c1, 200_001 + (f * 2 + 5) % n_courses),
            _ => (200_001 + (f * 2 + 3) % n_courses, 200_001 + (f * 2 + 7) % n_courses),
        };
        t.extend([[sid, 13, a], [sid, 13, b]]);
    }
    let snap = CountingSnap::new(&t);
    let q9 = [
        [Slot::Var(0), Slot::Const(Some(TermId(10))), Slot::Const(Some(TermId(100)))],
        [Slot::Var(1), Slot::Const(Some(TermId(10))), Slot::Const(Some(TermId(101)))],
        [Slot::Var(2), Slot::Const(Some(TermId(10))), Slot::Const(Some(TermId(102)))],
        [Slot::Var(0), Slot::Const(Some(TermId(11))), Slot::Var(1)],
        [Slot::Var(1), Slot::Const(Some(TermId(12))), Slot::Var(2)],
        [Slot::Var(0), Slot::Const(Some(TermId(13))), Slot::Var(2)],
    ];
    let bgp = Bgp { snap: &snap, w: 3, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    let mut noop = |_: &mut Vec<TermId>, _: &HashSet<usize>| {};
    let lf = bgp.leapfrog(&q9, &[UNBOUND; 3], Some(vec![0, 1, 2]));
    assert_eq!(sorted_rows(&lf, 3), sorted_rows(&bgp.eval_greedy(&q9, &[], vec![UNBOUND; 3], &mut noop, None), 3));
    assert!(!lf.is_empty());
    assert_eq!(bgp.count_leapfrog(&q9, Some(vec![0, 1, 2])), (lf.len() / 3) as u64);
    assert_eq!(snap.stateless_seeks.load(std::sync::atomic::Ordering::Relaxed), 0);

    // Non-small multi-way intersection (> LF_SMALL_LIST_MAX) + single-iterator leaf scan.
    let mut t2 = Vec::new();
    for x in 1..=200u64 {
        t2.push([x, 1, 999]);
        if x % 2 == 0 { t2.push([x, 2, 999]) }
        if x % 3 == 0 { t2.push([x, 3, 999]) }
        if x % 6 == 0 { for j in 0..12u64 { t2.push([x, 4, 1000 + x * 20 + j]) } }
    }
    let snap2 = CountingSnap::new(&t2);
    let pats2 = [
        [Slot::Var(0), Slot::Const(Some(TermId(1))), Slot::Const(Some(TermId(999)))],
        [Slot::Var(0), Slot::Const(Some(TermId(2))), Slot::Const(Some(TermId(999)))],
        [Slot::Var(0), Slot::Const(Some(TermId(3))), Slot::Const(Some(TermId(999)))],
        [Slot::Var(0), Slot::Const(Some(TermId(4))), Slot::Var(1)],
    ];
    let bgp2 = Bgp { snap: &snap2, w: 2, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    let lf2 = bgp2.leapfrog(&pats2, &[UNBOUND; 2], Some(vec![0, 1]));
    assert_eq!(sorted_rows(&lf2, 2), sorted_rows(&bgp2.eval_greedy(&pats2, &[], vec![UNBOUND; 2], &mut noop, None), 2));
    assert_eq!(bgp2.count_leapfrog(&pats2, Some(vec![0, 1])), ((200 / 6) * 12) as u64);

    // Disjoint large level-0 ranges (`lf_match_rest -> None`) and tiny-vs-large single-variable intersection.
    let mut t3 = Vec::new();
    for x in 1..=(LF_PAR_MIN as u64 + 100) { t3.extend([[x, 1, 999], [x + 1_000_000, 2, 999]]) }
    let snap3 = CountingSnap::new(&t3);
    let p2 = [[Slot::Var(0), Slot::Const(Some(TermId(1))), Slot::Const(Some(TermId(999)))], [Slot::Var(0), Slot::Const(Some(TermId(2))), Slot::Const(Some(TermId(999)))]];
    let bgp3 = Bgp { snap: &snap3, w: 1, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    assert!(bgp3.leapfrog(&p2, &[UNBOUND], None).is_empty() && bgp3.count_leapfrog(&p2, None) == 0);
    let mut t4: Vec<[u64; 3]> = (1..=500u64).map(|x| [x, 1, 999]).collect();
    t4.extend([10u64, 50, 250, 499, 777].into_iter().map(|x| [x, 2, 999]));
    let snap4 = CountingSnap::new(&t4);
    let bgp4 = Bgp { snap: &snap4, w: 1, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    assert_eq!(sorted_rows(&bgp4.leapfrog(&p2, &[UNBOUND], None), 1), [10, 50, 250, 499].into_iter().map(|x| vec![TermId(x)]).collect::<Vec<_>>());
    assert_eq!(bgp4.count_leapfrog(&p2, None), 4);
}

#[test]
fn leapfrog_and_membership_use_matching_rows_and_tail() {
    struct ZeroCopySnap { inner: Triples, use_tail: bool, tails: Vec<(Perm, Vec<[TermId; 2]>)> }
    impl ZeroCopySnap {
        fn rows(&self, perm: Perm, prefix: &[TermId]) -> Option<(usize, usize, &[[TermId; 3]])> {
            let rows = &self.inner.by_perm.iter().find(|(p, _)| *p == perm)?.1;
            let k = prefix.len();
            Some((rows.partition_point(|r| &r[..k] < prefix), rows.partition_point(|r| &r[..k] <= prefix), rows))
        }
    }
    impl Dictionary for ZeroCopySnap {
        fn lookup(&self, t: &Term) -> Result<Option<TermId>, StorageError> { self.inner.lookup(t) }
        fn resolve(&self, id: TermId) -> Result<Term, StorageError> { self.inner.resolve(id) }
        fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> { self.inner.with_term(id, f) }
    }
    impl Snapshot for ZeroCopySnap {
        fn scan<'b>(&'b self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> { self.inner.scan(perm, prefix) }
        fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> { self.inner.count(perm, prefix) }
        fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> { self.inner.seek(perm, prefix, target) }
        fn matching_rows(&self, perm: Perm, prefix: &[TermId]) -> Option<&[[TermId; 3]]> {
            if self.use_tail { return None }
            let (lo, hi, rows) = self.rows(perm, prefix)?;
            Some(&rows[lo..hi])
        }
        fn matching_tail(&self, perm: Perm, prefix: &[TermId]) -> Option<&[[TermId; 2]]> {
            if !self.use_tail || prefix.is_empty() { return None }
            let (lo, hi, _) = self.rows(perm, prefix)?;
            Some(&self.tails.iter().find(|(p, _)| *p == perm)?.1[lo..hi])
        }
    }
    let mut t = Vec::new();
    for x in 1..=30u64 {
        t.extend([[x, 10, 900], [x, 11, x + 100]]);
        if x % 2 == 0 { t.extend([[x, 11, x + 200], [x + 100, 12, 901]]) }
        if x % 3 == 0 { for j in 0..10u64 { t.push([x, 13, 1000 + x * 10 + j]) } }
    }
    let inner = Triples::new(&t);
    let tails: Vec<_> = inner.by_perm.iter().map(|(p, rs)| (*p, rs.iter().map(|r| [r[1], r[2]]).collect())).collect();
    let pats = [
        [Slot::Var(0), Slot::Const(Some(TermId(10))), Slot::Const(Some(TermId(900)))],
        [Slot::Var(0), Slot::Const(Some(TermId(11))), Slot::Var(1)],
        [Slot::Var(1), Slot::Const(Some(TermId(12))), Slot::Const(Some(TermId(901)))],
    ];
    let leaf = [[Slot::Var(0), Slot::Const(Some(TermId(10))), Slot::Const(Some(TermId(900)))], [Slot::Var(0), Slot::Const(Some(TermId(13))), Slot::Var(1)]];
    let mut noop = |_: &mut Vec<TermId>, _: &HashSet<usize>| {};
    for use_tail in [false, true] {
        let snap = ZeroCopySnap { inner: Triples::new(&t), use_tail, tails: tails.clone() };
        let bgp = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        let input: Vec<_> = (0..100).flat_map(|i| [TermId(1 + i * 7 % 45), UNBOUND]).collect();
        assert_eq!(bgp.extend_member_cursor(&pats[0], &input).unwrap(), bgp.extend_seq(&pats[0], &input));
        assert_eq!(sorted_rows(&bgp.leapfrog(&pats, &[UNBOUND; 2], Some(vec![0, 1])), 2), sorted_rows(&bgp.eval_greedy(&pats, &[], vec![UNBOUND; 2], &mut noop, None), 2));
        assert_eq!(sorted_rows(&bgp.leapfrog(&leaf, &[UNBOUND; 2], Some(vec![0, 1])), 2), sorted_rows(&bgp.eval_greedy(&leaf, &[], vec![UNBOUND; 2], &mut noop, None), 2));
    }
}

#[test]
fn parallel_extend_paths_match_serial_output() {
    let mut t = Vec::new();
    for s in 1..=2000u64 {
        for j in 0..(s % 4) { t.push([s, 1000, 1 + (s * 7 + j * 13) % 400]) }
        if s % 3 == 0 { t.push([s, 1001, 42]) }
    }
    // Small predicate for `extend_range`.
    for s in 1..=15u64 {
        t.push([s, 1002, 500 + s]);
    }
    let snap = Triples::new(&t);
    let n_rows = PAR_EXTEND_MIN_ROWS + 512;

    // 1. Parallel `extend_member_set` vs serial `extend_seq`.
    let w = 2;
    let rows: Vec<TermId> = (0..n_rows as u64)
        .flat_map(|i| [TermId(1 + (i * 2654435761) % 2100), UNBOUND])
        .collect();
    let bgp = Bgp { snap: &snap, w, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    let member_pat = [Slot::Var(0), Slot::Const(Some(TermId(1001))), Slot::Const(Some(TermId(42)))];
    assert_eq!(
        bgp.extend_member_set(&member_pat, &rows).expect("parallel member-set"),
        bgp.extend_seq(&member_pat, &rows)
    );

    // 2. Parallel `extend_hash` (whole-range) vs serial `extend_seq`.
    let hash_pat = [Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(1)];
    assert_eq!(
        bgp.extend_hash(&hash_pat, &rows).expect("parallel hash"),
        bgp.extend_seq(&hash_pat, &rows)
    );

    // 3. Parallel `extend_range` vs serial `extend_seq`.
    let w3 = 3;
    let range_rows: Vec<TermId> = (0..n_rows as u64)
        .flat_map(|i| [TermId(1 + i), UNBOUND, UNBOUND])
        .collect();
    let mut ranges = Ranges::new();
    ranges.insert(
        (TermId(1002), 2),
        ObjRange { objects: vec![TermId(502), TermId(505), TermId(509)], rows: 3 },
    );
    let bgp_r = Bgp { snap: &snap, w: w3, ranges: Some(&ranges), sorted_probe: false, interrupt: None, budget: None };
    let range_pat = [Slot::Var(1), Slot::Const(Some(TermId(1002))), Slot::Var(2)];
    let got = bgp_r.extend_range(&range_pat, &range_rows).expect("parallel range");
    // Filter `extend_seq` to the pushed object set for exact comparison.
    let allowed: HashSet<TermId> = [TermId(502), TermId(505), TermId(509)].into_iter().collect();
    let expected: Vec<TermId> = bgp_r.extend_seq(&range_pat, &range_rows)
        .chunks_exact(w3)
        .filter(|r| allowed.contains(&r[2]))
        .flat_map(|r| r.iter().copied())
        .collect();
    assert_eq!(got, expected);
}

#[test]
fn short_unary_intersections_preserve_order_multiplicity_and_limits() {
    let mut triples = Vec::new();
    // Two long lists, and prefixes just below and above the short cutoff.
    let cap = CHECK_ROWS as u64;
    for x in 1..=4 * cap {
        if x % 3 != 0 { triples.push([x, 500, 600]); }
        if x <= cap { triples.push([700, 501, 3 * x - 1]); }
        if x <= cap + 1 { triples.push([x, 502, 600]); }
    }
    // The first probe misses. Its successor 5 is the very next candidate,
    // and the final candidate is beyond the other list.
    for x in [3, 5, 6, 9, 2000] { triples.push([700, 503, x]); }
    for x in [5, 7, 8, 9, 10, 12] { triples.push([x, 504, 600]); }
    let snap = CountingSnap::new(&triples);
    let bgp = Bgp { snap: &snap, w: 4, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    let p = |id| Slot::Const(Some(TermId(id)));
    let v = Slot::Var(3);
    let left = [v, p(500), p(600)];
    let right = [p(700), p(501), v];
    let gap = [[p(700), p(503), v], [v, p(504), p(600)]];
    for (pair, values) in [
        ([left, right], (1..=cap).map(|x| 3 * x - 1).collect::<Vec<_>>()),
        (gap, vec![5, 9]),
        ([gap[0], gap[0]], vec![3, 5, 6, 9, 2000]),
    ] {
        let expected: Vec<_> = values.into_iter().map(TermId).collect();
        for pats in [pair, [pair[1], pair[0]]] {
            assert!(matches!(bgp.star_plan(&pats, 3), Some(StarPlan::Short(_))));
            assert_eq!(bgp.project_star_center(&pats, 3, false), expected);
            assert_eq!(bgp.project_star_center(&pats, 3, true), expected);
            assert_eq!(bgp.count_star(&pats, 3), (expected.len() as u64, expected.len() as u64));
        }
    }
    let large = [left, [v, p(502), p(600)]];
    assert!(matches!(bgp.star_plan(&large, 3), Some(StarPlan::General(_))));
    let expected: Vec<_> = (1..=cap + 1).filter(|x| x % 3 != 0).map(TermId).collect();
    assert_eq!(bgp.project_star_center(&large, 3, false), expected);
    assert_eq!(bgp.count_star(&[left, [v, p(999), p(600)]], 3), (0, 0));

    let budget = crate::MemoryBudget::new(8);
    let tiny = Bgp { budget: Some(&budget), ..bgp };
    assert_eq!(tiny.count_star(&gap, 3), (2, 2));
    assert!(std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        tiny.project_star_center(&gap, 3, false)
    })).unwrap_err().is::<crate::OverBudgetStop>());

    let interrupt = crate::Interrupt::new();
    interrupt.cancel();
    let cancelled = Bgp { interrupt: Some(&interrupt), ..bgp };
    assert!(std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        cancelled.count_star(&gap, 3)
    })).unwrap_err().is::<crate::Interrupted>());
}

#[test]
fn project_star_center_matches_standard_bgp_bag_multiplicity() {
    let mut t = Vec::new();
    // 120 centers (exercises parallel path >= 64) with varying leaf fanouts and some missing leaves.
    for c in 1..=120u64 {
        if c % 5 != 0 { t.push([c, 100, 900]); } // ?c rdf:type <T>
        for j in 0..(c % 4) { t.push([c, 101, 1000 + c * 10 + j]); } // 0..3 leaves
        for j in 0..(1 + c % 3) { t.push([c, 102, 2000 + c * 10 + j]); } // 1..3 leaves
        if c % 2 == 0 {
            t.push([3000 + c, 103, c]); // incoming edge (?s 103 ?c)
            if c % 4 == 0 { t.push([4000 + c, 103, c]); }
        }
    }
    let snap = Triples::new(&t);
    let pats = [
        [Slot::Var(0), Slot::Const(Some(TermId(100))), Slot::Const(Some(TermId(900)))],
        [Slot::Var(0), Slot::Const(Some(TermId(101))), Slot::Var(1)],
        [Slot::Var(0), Slot::Const(Some(TermId(102))), Slot::Var(2)],
        [Slot::Var(3), Slot::Const(Some(TermId(103))), Slot::Var(0)],
    ];
    let bgp = Bgp { snap: &snap, w: 4, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    let mut noop = |_: &mut Vec<TermId>, _: &HashSet<usize>| {};
    let full = bgp.eval_greedy(&pats, &[], vec![UNBOUND; 4], &mut noop, None);
    let mut expected_bag: Vec<TermId> = full.as_chunks::<4>().0.iter().map(|r| r[0]).collect();
    expected_bag.sort();
    let mut expected_distinct = expected_bag.clone();
    expected_distinct.dedup();

    let got_bag = bgp.project_star_center(&pats, 0, false);
    let got_distinct = bgp.project_star_center(&pats, 0, true);
    assert_eq!(got_bag, expected_bag, "exact bag multiplicity must match standard BGP");
    assert_eq!(got_distinct, expected_distinct, "distinct projection must match deduplicated BGP");
    assert_eq!(bgp.count_star(&pats, 0), (got_bag.len() as u64, got_distinct.len() as u64));

    // All-list star (no leaf probes): every matching center has multiplicity 1.
    let list_only = [
        [Slot::Var(0), Slot::Const(Some(TermId(100))), Slot::Const(Some(TermId(900)))],
    ];
    let bgp1 = Bgp { snap: &snap, w: 1, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    let got_list = bgp1.project_star_center(&list_only, 0, false);
    let expected_list: Vec<TermId> = (1..=120u64).filter(|c| c % 5 != 0).map(TermId).collect();
    assert_eq!(got_list, expected_list);
}

#[test]
fn project_star_center_parallel_large_all_leaf_star_preserves_order_and_multiplicity() {
    let n_centers = (PAR_STAR_MIN_CANDIDATES + 2000) as u64;
    let mut t = Vec::with_capacity((n_centers * 5) as usize);
    let mut expected_bag = Vec::new();
    let mut expected_distinct = Vec::new();
    for c in 1..=n_centers {
        // Pattern 0 (smallest): 1..=2 leaves per center (lead_is_probe = true, lists.len() == 1).
        let m0 = 1 + (c % 2);
        for j in 0..m0 { t.push([c, 200, 100_000 + c * 4 + j]); }
        // Pattern 1: missing on c % 7 == 0, otherwise 1..=3 leaves.
        let m1 = if c % 7 == 0 { 0 } else { 1 + (c % 3) };
        for j in 0..m1 { t.push([c, 201, 200_000 + c * 4 + j]); }
        // Pattern 2: incoming edge (?s 202 ?c), 1..=2 leaves except c % 11 == 0.
        let m2 = if c % 11 == 0 { 0 } else { 1 + ((c / 3) % 2) };
        for j in 0..m2 { t.push([300_000 + c * 4 + j, 202, c]); }
        let mult = m0 * m1 * m2;
        if mult > 0 {
            expected_distinct.push(TermId(c));
            expected_bag.resize(expected_bag.len() + mult as usize, TermId(c));
        }
    }
    let snap = Triples::new(&t);
    let pats = [
        [Slot::Var(0), Slot::Const(Some(TermId(200))), Slot::Var(1)],
        [Slot::Var(0), Slot::Const(Some(TermId(201))), Slot::Var(2)],
        [Slot::Var(3), Slot::Const(Some(TermId(202))), Slot::Var(0)],
    ];
    let bgp = Bgp { snap: &snap, w: 4, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    let got_bag = bgp.project_star_center(&pats, 0, false);
    let got_distinct = bgp.project_star_center(&pats, 0, true);
    assert_eq!(got_bag, expected_bag);
    assert_eq!(got_distinct, expected_distinct);
    assert_eq!(bgp.count_star(&pats, 0), (expected_bag.len() as u64, expected_distinct.len() as u64));
}

#[test]
fn count_binary_last_probe_cache_matches_stateless_count() {
    let mut t = Vec::new();
    for s in 1..=20u64 {
        t.push([s, 100, 900]);
        for j in 0..(s % 4 + 1) {
            t.push([s, 101, 1000 + s * 10 + j]);
        }
    }
    let snap = CountingSnap::new(&t);
    let pats = [
        [Slot::Var(0), Slot::Const(Some(TermId(100))), Slot::Const(Some(TermId(900)))],
        [Slot::Var(0), Slot::Const(Some(TermId(101))), Slot::Var(1)],
    ];
    let bgp = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    let mut noop = |_: &mut Vec<TermId>, _: &HashSet<usize>| {};
    let expected = (bgp.eval_greedy(&pats, &[], vec![UNBOUND; 2], &mut noop, None).len() / 2) as u64;
    assert_eq!(bgp.count_binary(&pats, Some(&[0, 1])), expected);
    assert_eq!(bgp.count_binary(&pats, None), expected);
    // Repeated identical terminal probes on `?0` hit the 1-entry cache in `count_binary`.
    let pats_dup = [
        [Slot::Var(0), Slot::Const(Some(TermId(101))), Slot::Var(1)],
        [Slot::Var(0), Slot::Const(Some(TermId(100))), Slot::Const(Some(TermId(900)))],
    ];
    let expected_dup = (bgp.eval_greedy(&pats_dup, &[], vec![UNBOUND; 2], &mut noop, None).len() / 2) as u64;
    assert_eq!(bgp.count_binary(&pats_dup, Some(&[0, 1])), expected_dup);
}

#[test]
fn triangle_intersections_match_leapfrog_in_order_even_with_hubs_and_holes() {
    let mut triples = Vec::new();
    let mut expected = Vec::new();
    let n = LF_PAR_MIN as u64 / 4;
    // Four seed edges per a, mixed orientations. Only one trailing relation
    // is at least four times larger. Both sides include >4096-neighbor hubs.
    for i in 0..n {
        let a = 100_000 + i;
        if i % 17 != 1 { triples.push([a, 20, 1]); }
        for offset in 0..if i == 0 { 5000 } else { 18 } {
            triples.push([300_000 + i * 2 + offset, 11, a]);
        }
        for j in 0..4 {
            let b = 200_000 + i * 4 + j;
            triples.push([b, 10, a]);
            if j != 3 { triples.push([2, 21, b]); }
            let degree = if i == 2 && j == 1 { 5000 } else if j == 2 { 0 } else { 3 };
            for offset in 0..degree {
                let c = 300_000 + i * 2 + j + offset;
                triples.push([b, 12, c]);
                if i % 17 != 1 && j != 3 && c % 7 != 0 && c < 305_000
                    && j + offset < if i == 0 { 5000 } else { 18 }
                {
                    expected.extend_from_slice(&[TermId(c), UNBOUND, TermId(b), UNBOUND, TermId(a)]);
                }
            }
        }
    }
    for c in 300_000..305_000 {
        if c % 7 != 0 { triples.push([c, 22, 3]); }
    }
    // An alternative unary label is numerous enough to qualify, but spans
    // more IDs than a bounded bitmap can represent.
    for i in 0..n { triples.push([100_000 + i, 23, 1]); }
    triples.push([1 << 50, 23, 1]);
    // A broad alternative label is checked only after intersection.
    for c in 300_000..330_000 {
        if c % 7 != 0 { triples.push([c, 24, 3]); }
    }
    let snap = CountingSnap::new(&triples);
    let p = |id| Slot::Const(Some(TermId(id)));
    let (a, b, c) = (Slot::Var(4), Slot::Var(2), Slot::Var(0));
    let pats = [
        [b, p(10), a], [c, p(11), a], [b, p(12), c],
        [a, p(20), p(1)], [p(2), p(21), b], [c, p(22), p(3)],
    ];
    let bgp = Bgp { snap: &snap, w: 5, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    let row = [UNBOUND; 5];
    let counts: Vec<_> = bgp.const_counts(&pats).collect();
    let (order, plans) = lf_plan(&pats, &counts, Some(vec![4, 2, 0]));
    assert!(!expected.is_empty());
    let (out, _) = bgp.triangle(&order, &plans, &counts, Some(&row)).expect("triangle kernel");
    assert_eq!(out, expected);
    assert_eq!(bgp.count_leapfrog(&pats, Some(order.clone())), (out.len() / row.len()) as u64);

    let budget = crate::MemoryBudget::new(8 << 20);
    let ordinary = Bgp { budget: Some(&budget), ..bgp };
    assert!(ordinary.triangle(&order, &plans, &counts, Some(&row)).is_none());
    assert_eq!(ordinary.leapfrog(&pats, &row, Some(order.clone())), expected);
    let duplicate: Vec<_> = pats.iter().copied().chain([pats[1]]).collect();
    let duplicate_counts: Vec<_> = bgp.const_counts(&duplicate).collect();
    let (_, duplicate_plans) = lf_plan(&duplicate, &duplicate_counts, Some(order.clone()));
    assert!(bgp.triangle(&order, &duplicate_plans, &duplicate_counts, Some(&row)).is_none());

    let mut late = pats;
    late[5] = [c, p(24), p(3)];
    let late_counts: Vec<_> = bgp.const_counts(&late).collect();
    let (_, late_plans) = lf_plan(&late, &late_counts, Some(order.clone()));
    let (late_out, _) = bgp.triangle(&order, &late_plans, &late_counts, Some(&row)).unwrap();
    assert_eq!(late_out, ordinary.leapfrog(&late, &row, Some(order.clone())));
    assert_eq!(bgp.count_leapfrog(&late, Some(order.clone())), (late_out.len() / row.len()) as u64);

    let mut sparse = pats;
    sparse[3] = [a, p(23), p(1)];
    let sparse_counts: Vec<_> = bgp.const_counts(&sparse).collect();
    let (_, sparse_plans) = lf_plan(&sparse, &sparse_counts, Some(order.clone()));
    assert!(bgp.triangle(&order, &sparse_plans, &sparse_counts, Some(&row)).is_none());

    let interrupt = crate::Interrupt::new();
    interrupt.cancel();
    let cancelled = Bgp { interrupt: Some(&interrupt), ..bgp };
    assert!(std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        cancelled.triangle(&order, &plans, &counts, None)
    })).unwrap_err().is::<crate::Interrupted>());
}

#[test]
fn leapfrog_rechecks_every_other_iterator_after_a_middle_seek_advances() {
    // All lists exceed the small-list cutoff. The second iterator advances
    // 1 to 2. Checking it twice would incorrectly emit 2, absent from #3.
    let mut triples = Vec::new();
    for list in 0..4 {
        for x in 1 + list..=LF_SMALL_LIST_MAX as u64 + 1 + 2 * list {
            triples.push([42, 100 + list, x]);
        }
    }
    let snap = Triples::new(&triples);
    let bgp = Bgp { snap: &snap, w: 1, ranges: None, sorted_probe: false, interrupt: None, budget: None };
    let p = |id| Slot::Const(Some(TermId(id)));
    let pats: Vec<_> = (0..4).map(|list| [p(42), p(100 + list), Slot::Var(0)]).collect();
    for n in 2..=4 {
        let expected: Vec<_> = (n as u64..=LF_SMALL_LIST_MAX as u64 + 1).map(TermId).collect();
        assert_eq!(bgp.leapfrog(&pats[..n], &[UNBOUND], None), expected, "{n} lists");
        assert_eq!(bgp.count_leapfrog(&pats[..n], None), expected.len() as u64);
    }
}

#[test]
fn disconnected_product_scans_once_and_checks_the_whole_budget_before_reading() {
    let snap = Triples::new(&[[1, 9, 5], [1, 9, 3], [4, 9, 4], [2, 8, 3]]);
    let rows: Vec<_> = [13, 7, 13].into_iter().flat_map(|x| [TermId(x), UNBOUND, UNBOUND, UNBOUND]).collect();
    let c = |id| Slot::Const(Some(TermId(id)));
    let v = Slot::Var;
    for (pat, matches) in [
        ([v(2), c(9), v(1)], 3), ([v(2), v(1), v(3)], 4),
        ([c(1), v(2), c(5)], 1), ([v(2), c(9), c(3)], 1),
        ([c(1), c(9), v(1)], 2), ([c(1), c(7), v(3)], 0),
    ] {
        let bgp = Bgp { snap: &snap, w: 4, ranges: None, sorted_probe: true, interrupt: None, budget: None };
        let expected = bgp.extend_seq(&pat, &rows);
        assert_eq!(expected.len(), matches * rows.len());
        snap.scans.store(0, AtomicOrdering::Relaxed);
        assert_eq!(bgp.extend_via(&pat, &rows), (expected.clone(), "product"));
        assert_eq!(snap.scans.load(AtomicOrdering::Relaxed), 1);
        let bytes = (rows.len() + expected.len()) as u64 * 8;
        let limit = crate::MemoryBudget::new(bytes);
        let exact = Bgp { budget: Some(&limit), ..bgp };
        assert_eq!(exact.extend(&pat, &rows), expected);
        let limit = crate::MemoryBudget::new(bytes - 1);
        let tight = Bgp { budget: Some(&limit), ..bgp };
        snap.scans.store(0, AtomicOrdering::Relaxed);
        let stop = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| tight.extend(&pat, &rows)));
        assert!(stop.unwrap_err().is::<crate::OverBudgetStop>());
        assert_eq!(snap.scans.load(AtomicOrdering::Relaxed), 0);
    }
}

#[test]
fn product_guards_mixed_bindings_self_loops_and_single_rows() {
    let snap = Triples::new(&[[1, 9, 5], [4, 9, 4]]);
    let p = Slot::Const(Some(TermId(9)));
    let rows = [UNBOUND, UNBOUND, TermId(1), UNBOUND];
    let pat = [Slot::Var(0), p, Slot::Var(1)];
    let eq = [Slot::Var(0), p, Slot::Var(0)];
    let limit = crate::MemoryBudget::new(40);
    let bgp = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: true, interrupt: None, budget: Some(&limit) };
    assert!(bgp.extend_product(&pat, &rows).is_none());
    assert!(bgp.extend_product(&eq, &rows[..2]).is_none());
    assert_eq!(bgp.extend(&eq, &rows[..2]), [TermId(4), UNBOUND]);
    snap.scans.store(0, AtomicOrdering::Relaxed);
    let stop = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| bgp.extend(&pat, &rows[..2])));
    assert!(stop.unwrap_err().is::<crate::OverBudgetStop>());
    assert_eq!(snap.scans.load(AtomicOrdering::Relaxed), 0);
    let normal = Bgp { budget: None, ..bgp };
    assert_eq!(normal.extend(&pat, &rows), normal.extend_seq(&pat, &rows));
    let interrupt = crate::Interrupt::new();
    interrupt.cancel();
    let cancelled = Bgp { interrupt: Some(&interrupt), ..normal };
    let stop = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| cancelled.extend(&pat, &[UNBOUND; 4])));
    assert!(stop.unwrap_err().is::<crate::limits::Interrupted>());
}

#[test]
fn disconnected_equalities_scan_once_and_charge_only_matching_rows() {
    let snap = Triples::new(&[
        [1, 1, 1], [2, 2, 2], [1, 1, 4], [1, 2, 1], [4, 1, 1], [2, 1, 8], [5, 6, 7],
    ]);
    // Preserve duplicate inputs, holes and unrelated columns in their original order.
    let rows: Vec<_> = [7, 13, 7].into_iter().flat_map(|x| {
        [TermId(x), UNBOUND, UNBOUND, TermId(17)]
    }).collect();
    let c = |id| Slot::Const(Some(TermId(id)));
    let v = Slot::Var;
    let bgp = Bgp { snap: &snap, w: 4, ranges: None, sorted_probe: true, interrupt: None, budget: None };
    for pat in [
        [v(2), c(1), v(2)], [v(2), v(2), c(1)], [c(1), v(2), v(2)],
        [v(2), v(1), v(2)], [v(1), v(2), v(2)], [v(2), v(2), v(1)],
        [v(2), v(2), v(2)], [v(2), c(6), v(2)],
    ] {
        let expected = bgp.extend_seq(&pat, &rows);
        let bytes = (rows.len() + expected.len()) as u64 * 8;
        let limit = crate::MemoryBudget::new(bytes);
        let exact = Bgp { budget: Some(&limit), ..bgp };
        for plan in [&bgp, &exact] {
            snap.scans.store(0, AtomicOrdering::Relaxed);
            assert_eq!(plan.extend_via(&pat, &rows), (expected.clone(), "product"), "{pat:?}");
            assert_eq!(snap.scans.load(AtomicOrdering::Relaxed), 1);
        }
        if !expected.is_empty() {
            let limit = crate::MemoryBudget::new(bytes - 1);
            let tight = Bgp { budget: Some(&limit), ..bgp };
            let stop = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| tight.extend(&pat, &rows)));
            assert!(stop.unwrap_err().is::<crate::OverBudgetStop>());
        }
        let mut mixed = rows.clone();
        mixed[6] = TermId(1);
        assert!(bgp.extend_product(&pat, &mixed).is_none());
        assert_eq!(bgp.extend(&pat, &mixed), bgp.extend_seq(&pat, &mixed));
    }
}

#[test]
fn over_budget_parallel_probe_stops_before_reading_the_entire_input() {
    let snap = Triples::new(&[[7, 9, 9], [7, 9, 10], [7, 9, 11]]);
    let rows: Vec<_> = (0..(8 * MORSEL)).flat_map(|_| [TermId(7), UNBOUND, UNBOUND]).collect();
    let budget = crate::MemoryBudget::new((rows.len() * 8 + 64 * 3 * 8) as u64);
    let bgp = Bgp { snap: &snap, w: 3, ranges: None, sorted_probe: false, interrupt: None, budget: Some(&budget) };
    let pat = [Slot::Var(0), Slot::Var(1), Slot::Var(2)];
    let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| bgp.extend(&pat, &rows)));
    assert!(result.unwrap_err().is::<crate::OverBudgetStop>());
    assert!(snap.scans.load(AtomicOrdering::Relaxed) < MORSEL);
}

#[test]
fn sorted_membership_compacts_only_bound_keys_and_preserves_duplicate_order() {
    let mut edges = Vec::new();
    for key in (1..=MERGE_MIN_ROWS as u64).filter(|k| k % 3 == 1) {
        edges.push([key, 9001, 9002]);
        edges.push([9002, 9003, key]);
    }
    let snap = Triples::new(&edges);
    let input: Vec<_> = (0..MERGE_MIN_ROWS as u64).flat_map(|i| {
        [TermId(20000 + i), TermId(2 + i / 2), UNBOUND]
    }).collect();
    let c = |v| Slot::Const(Some(TermId(v)));
    let plan = Bgp { snap: &snap, w: 3, ranges: None, sorted_probe: true, interrupt: None, budget: None };
    let bytes = (input.len() * 8) as u64;
    let budget = crate::MemoryBudget::new(bytes);
    let bounded = Bgp { budget: Some(&budget), ..plan };
    for pat in [[Slot::Var(1), c(9001), c(9002)], [c(9002), c(9003), Slot::Var(1)]] {
        let expected = plan.extend_seq(&pat, &input);
        let rows = input.clone();
        let ptr = rows.as_ptr();
        snap.scans.store(0, AtomicOrdering::Relaxed);
        let observed = bounded.eval_order(&[pat], &[0], rows, &mut |_, _| {}, None);
        assert_eq!(observed, expected);
        assert_eq!(observed.as_ptr(), ptr);
        assert_eq!(snap.scans.load(AtomicOrdering::Relaxed), 1);
        for replacement in [UNBOUND, TermId(1), TermId(10000)] {
            let mut unordered = input.clone();
            unordered[3 * 75 + 1] = replacement;
            let before = unordered.clone();
            assert!(!bounded.retain_members(&pat, &mut unordered));
            assert_eq!(unordered, before);
        }
        let interrupt = crate::Interrupt::new();
        interrupt.cancel();
        let cancelled = Bgp { interrupt: Some(&interrupt), ..bounded };
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            cancelled.retain_members(&pat, &mut input.clone())
        }));
        assert!(result.unwrap_err().is::<crate::limits::Interrupted>());
        let tight = crate::MemoryBudget::new(bytes - 1);
        let limited = Bgp { budget: Some(&tight), ..plan };
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            limited.retain_members(&pat, &mut input.clone())
        }));
        assert!(result.unwrap_err().is::<crate::OverBudgetStop>());
    }
}

#[test]
fn sorted_membership_seeks_across_sparse_gaps_once() {
    let snap = CountingSnap::new(&(1..=1000).map(|i| [i * 10, 3, 4]).collect::<Vec<_>>());
    let pat = [Slot::Var(0), Slot::Const(Some(TermId(3))), Slot::Const(Some(TermId(4)))];
    let budget = crate::MemoryBudget::new(1 << 20);
    let plan = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: false, interrupt: None, budget: Some(&budget) };
    let mut input = Vec::new();
    for key in [1, 3, 4, 10, 201, 210, 10001] {
        for i in 0..MERGE_MIN_ROWS as u64 { input.extend([TermId(key), TermId(100 + i)]) }
    }
    let expected = plan.extend_seq(&pat, &input);
    assert!(plan.retain_members(&pat, &mut input));
    assert_eq!(input, expected);
    assert_eq!(snap.probe_seeks.load(AtomicOrdering::Relaxed), 3);
    assert_eq!(snap.inner.scans.load(AtomicOrdering::Relaxed), 0);
    let mut empty = vec![TermId(11000); 2 * MERGE_MIN_ROWS];
    assert!(plan.retain_members(&pat, &mut empty));
    assert!(empty.is_empty());
    assert_eq!(empty.capacity(), 0);
}

#[test]
fn leapfrog_admits_complete_rows_at_the_exact_shared_output_boundary() {
    let v = Slot::Var;
    let c = |id| Slot::Const(Some(TermId(id)));
    let cycle = [
        [v(3), c(11), v(1)], [v(3), c(12), v(4)],
        [v(1), c(13), v(0)], [v(4), c(14), v(0)],
    ];
    let initial = [UNBOUND, UNBOUND, TermId(100), UNBOUND, UNBOUND];
    for roots in [17, LF_PAR_MIN] {
        let mut edges = Vec::new();
        let mut expected = Vec::new();
        for i in 1..=roots as u64 {
            let a = i * 10;
            edges.extend([[a, 11, a + 1], [a, 12, a + 2]]);
            // Some keys fail the last intersection. Others have two hits.
            for k in [a + 3, a + 4] {
                edges.push([a + 1, 13, k]);
                if i % 3 != 0 {
                    edges.push([a + 2, 14, k]);
                    expected.extend([TermId(k), TermId(a + 1), TermId(100), TermId(a), TermId(a + 2)]);
                }
            }
        }
        let snap = CountingSnap::new(&edges);
        let bytes = (expected.len() * 8) as u64;
        let budget = crate::MemoryBudget::new(bytes + 7);
        let _held = budget.try_charge(7).unwrap();
        let plan = Bgp { snap: &snap, w: 5, ranges: None, sorted_probe: false, interrupt: None, budget: Some(&budget) };
        let run = || plan.leapfrog(&cycle, &initial, Some(vec![3, 1, 4, 0]));
        assert_eq!(run(), expected);
        for extra in [1, bytes] {
            let _reserve = budget.try_charge(extra).unwrap();
            snap.probe_seeks.store(0, AtomicOrdering::Relaxed);
            let err = std::panic::catch_unwind(std::panic::AssertUnwindSafe(run)).unwrap_err();
            let refusal = err.downcast::<crate::OverBudgetStop>().unwrap().0;
            assert_eq!(refusal.available, bytes - extra);
            assert_eq!(refusal.requested, if extra == 1 { bytes } else { 40 });
            if extra == bytes && roots == LF_PAR_MIN {
                assert!(snap.probe_seeks.load(AtomicOrdering::Relaxed) < roots);
            }
        }
        assert_eq!(budget.used(), 7);
    }
}

#[test]
fn leapfrog_charges_complete_bindings_at_full_row_width() {
    let snap = Triples::new(&[[1, 2, 3], [4, 2, 3], [5, 2, 6]]);
    let budget = crate::MemoryBudget::new(31);
    let plan = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: false, interrupt: None, budget: Some(&budget) };
    let pattern = |o| [Slot::Var(1), Slot::Const(Some(TermId(2))), Slot::Const(Some(TermId(o)))];
    let row = [UNBOUND; 2];
    let held = budget.try_charge(31).unwrap();
    assert!(plan.leapfrog(&[pattern(3), pattern(6)], &row, None).is_empty());
    drop(held);
    let stop = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| plan.leapfrog(&[pattern(3)], &row, None)));
    assert_eq!(stop.unwrap_err().downcast::<crate::OverBudgetStop>().unwrap().0.requested, 32);
}

#[test]
fn leapfrog_reuses_only_independent_suffixes_within_the_same_prefix() {
    let v = Slot::Var;
    let c = |id| Slot::Const(Some(TermId(id)));
    let pats = [
        [v(0), c(11), v(4)], [v(0), c(12), v(2)], [v(0), c(13), v(3)],
        [v(2), c(14), v(5)], [v(3), c(15), v(5)],
    ];
    let mut triples = Vec::new();
    let mut expected = Vec::new();
    // The leaf has 128 witnesses per prefix. The cycle following it
    // accepts two, zero and one rows respectively for these three roots.
    for (a, hits) in [(10, 2), (20, 0), (30, 1)] {
        triples.extend([[a, 12, a + 1], [a, 13, a + 2], [a + 2, 15, 99]]);
        for y in 0..2 { triples.push([a + 1, 14, 50 + y]); }
        for y in 0..hits { triples.push([a + 2, 15, 50 + y]); }
        for x in 100..228 {
            triples.push([a, 11, x]);
            for y in 0..hits {
                expected.extend([a, 7, a + 1, a + 2, x, 50 + y].map(TermId));
            }
        }
    }
    let snap = CountingSnap::new(&triples);
    let bytes = (expected.len() * 8) as u64;
    let budget = crate::MemoryBudget::new(bytes);
    let bgp = Bgp { snap: &snap, w: 6, ranges: None, sorted_probe: true, interrupt: None, budget: Some(&budget) };
    let mut initial = [UNBOUND; 6];
    initial[1] = TermId(7);
    let order = || Some(vec![0, 4, 2, 3, 5]);
    let run = || bgp.leapfrog(&pats, &initial, order());
    assert_eq!(run(), expected);
    assert!(snap.probe_seeks.load(AtomicOrdering::Relaxed) < 64);
    snap.probe_seeks.store(0, AtomicOrdering::Relaxed);
    assert_eq!(bgp.count_leapfrog(&pats, order()), (expected.len() / 6) as u64);
    assert!(snap.probe_seeks.load(AtomicOrdering::Relaxed) < 64);
    let _held = budget.try_charge(1).unwrap();
    let failure = std::panic::catch_unwind(std::panic::AssertUnwindSafe(run)).unwrap_err();
    let refusal = failure.downcast::<crate::OverBudgetStop>().unwrap().0;
    assert_eq!((refusal.requested, refusal.available), (bytes, bytes - 1));
    assert_eq!(budget.used(), 1);
}

#[test]
fn leapfrog_replays_nested_closed_variables_across_check_boundaries() {
    let v = Slot::Var;
    let c = |id| Slot::Const(Some(TermId(id)));
    let pats = [
        [v(1), c(11), v(0)], [v(1), c(12), v(2)], [v(0), c(13), v(1)], [v(1), c(14), v(3)],
    ];
    let mut triples = vec![[1, 11, 4], [1, 11, 5], [1, 11, 6], [4, 13, 1], [6, 13, 1], [1, 12, 8], [1, 12, 9]];
    let mut expected = Vec::new();
    for z in 1..=LF_CHECK_ROWS as u64 + 19 { triples.push([1, 14, z]); }
    for x in [4, 6] {
        for y in [8, 9] {
            for z in 1..=LF_CHECK_ROWS as u64 + 19 {
                expected.extend([x, 1, y, z].map(TermId));
            }
        }
    }
    let snap = Triples::new(&triples);
    let bgp = Bgp { snap: &snap, w: 4, ranges: None, sorted_probe: true, interrupt: None, budget: None };
    let order = || Some(vec![1, 0, 2, 3]);
    assert_eq!(bgp.leapfrog(&pats, &[UNBOUND; 4], order()), expected);
    assert_eq!(bgp.count_leapfrog(&pats, order()), (expected.len() / 4) as u64);
}
