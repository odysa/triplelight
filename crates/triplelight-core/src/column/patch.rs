//! A request-local splice over an immutable layout. Only changed subject
//! runs need new codes. Empty runs mask deletions, including an entire page.
//! The original dictionary stays shared even when a new object is appended.
use super::{MAX_LANES, PredicateColumn, TermId};
use std::collections::HashMap;
use std::sync::{Arc, OnceLock};

fn tracing() -> bool {
    static TRACE: OnceLock<bool> = OnceLock::new();
    *TRACE.get_or_init(|| std::env::var_os("TRIPLELIGHT_TRACE_PLAN").is_some())
}

struct Run {
    subject: TermId,
    start: u32,
    end: u32,
}

pub(super) struct Changes {
    extra: Box<[TermId]>,
    runs: Box<[Run]>,
    codes: Box<[u32]>,
}

impl Changes {
    pub(super) fn bytes(&self) -> usize {
        self.extra.len() * 8 + self.runs.len() * size_of::<Run>() + self.codes.len() * 4
    }

    fn trace(&self, predicate: TermId, adds: usize, dels: usize) {
        if tracing() {
            let new = self.codes.len();
            let old = new + dels - adds;
            eprintln!(
                "column_patch status=applied predicate={} edits={} subjects={} old={old} new={new} bytes={}",
                predicate.0,
                adds + dels,
                self.runs.len(),
                self.bytes()
            );
        }
    }

    pub(super) fn extra(&self) -> &[TermId] {
        &self.extra
    }

    pub(super) fn updates(&self) -> Updates<'_> {
        Updates {
            runs: &self.runs,
            codes: &self.codes,
        }
    }
}

#[derive(Clone, Copy, Default)]
pub(super) struct Updates<'a> {
    runs: &'a [Run],
    codes: &'a [u32],
}

impl<'a> Updates<'a> {
    pub(super) fn first(&self) -> Option<TermId> {
        self.runs.first().map(|r| r.subject)
    }

    pub(super) fn through(&mut self, last: TermId) -> Self {
        let n = self.runs.iter().take_while(|r| r.subject <= last).count();
        let (runs, tail) = self.runs.split_at(n);
        self.runs = tail;
        Self {
            runs,
            codes: self.codes,
        }
    }

    pub(super) fn take(&mut self, subject: TermId) -> Option<&'a [u32]> {
        let (r, tail) = self.runs.split_first()?;
        if r.subject != subject {
            return None;
        }
        self.runs = tail;
        Some(&self.codes[r.start as usize..r.end as usize])
    }
}

type Triple = [TermId; 3];

fn take_run<'a>(rows: &mut &'a [Triple], subject: TermId) -> &'a [Triple] {
    let end = rows.iter().take_while(|r| r[1] == subject).count();
    let (run, rest) = rows.split_at(end);
    *rows = rest;
    run
}

struct Builder<'a> {
    base: &'a [TermId],
    added: HashMap<TermId, u32>,
    extra: Vec<TermId>,
    runs: Vec<Run>,
    codes: Vec<u32>,
    remaining: usize,
}

impl<'a> Builder<'a> {
    fn new(base: &'a [TermId], adds: &[Triple], edits: usize, check: &dyn Fn()) -> Self {
        // Index only IDs found in the delta. Reuse codes even when the
        // corresponding base edge belongs to another subject.
        let mut added = HashMap::new();
        for r in adds {
            added.insert(r[2], 0);
        }
        let mut missing = added.len();
        for (i, &o) in base.iter().enumerate().skip(1) {
            if missing == 0 {
                break;
            }
            if i.is_multiple_of(4096) {
                check();
            }
            if let Some(code) = added.get_mut(&o) {
                *code = i as u32;
                missing -= 1;
            }
        }
        Self {
            base,
            added,
            extra: Vec::with_capacity(missing),
            runs: Vec::with_capacity(edits),
            codes: Vec::with_capacity(adds.len()),
            remaining: (1 << 20) / size_of::<u32>(),
        }
    }

    fn push_added(&mut self, o: TermId) -> Option<()> {
        let code = self.added.get_mut(&o)?;
        if *code == 0 {
            let next = self.base.len() + self.extra.len();
            if o.0 == 0 || next == MAX_LANES {
                return None;
            }
            *code = next as u32;
            self.extra.push(o);
        }
        self.codes.push(*code);
        Some(())
    }

    // All three runs are in object ID order, independently of local code
    // order. Merge in one pass, rejecting duplicate adds or missing deletes.
    fn splice(
        &mut self,
        subject: TermId,
        old: &[u32],
        mut adds: &[Triple],
        mut dels: &[Triple],
        check: &dyn Fn(),
    ) -> Option<()> {
        // Charge both input and output degree before copying a run. Even a
        // single edit to a hub can be expensive. At most 1 MiB of u32 codes.
        let degree = old.len().checked_sub(dels.len())? + adds.len();
        let Some(remaining) = self.remaining.checked_sub(old.len() + degree) else {
            if tracing() {
                let predicate = adds.first().or(dels.first())?[0];
                eprintln!(
                    "column_patch status=fallback predicate={} reason=degree",
                    predicate.0
                );
            }
            return None;
        };
        if self.remaining / 4096 != remaining / 4096 {
            check();
        }
        self.remaining = remaining;
        let start = self.codes.len() as u32;
        for &code in old {
            let o = self.base[code as usize];
            while let Some((r, rest)) = adds.split_first() {
                if r[2] > o {
                    break;
                }
                if r[2] == o {
                    return None;
                }
                self.push_added(r[2])?;
                adds = rest;
            }
            if let Some((r, rest)) = dels.split_first()
                && r[2] == o
            {
                dels = rest;
            } else {
                self.codes.push(code);
            }
        }
        for r in adds {
            self.push_added(r[2])?;
        }
        if !dels.is_empty() {
            return None;
        }
        self.runs.push(Run {
            subject,
            start,
            end: self.codes.len() as u32,
        });
        Some(())
    }

    fn finish(self) -> Changes {
        Changes {
            extra: self.extra.into_boxed_slice(),
            runs: self.runs.into_boxed_slice(),
            codes: self.codes.into_boxed_slice(),
        }
    }
}

impl PredicateColumn {
    /// Bound the request-local run directory to 256 KiB even if every edit
    /// touches a different subject. Storage checks this before probing the cache.
    pub(super) const MAX_PATCH_EDITS: usize = (256 << 10) / size_of::<Run>();

    /// Check the index budget before requesting a base projection.
    pub fn patch_fits(predicate: TermId, edits: usize) -> bool {
        if edits <= Self::MAX_PATCH_EDITS {
            return true;
        }
        if tracing() {
            eprintln!(
                "column_patch status=fallback predicate={} edits={edits} reason=index",
                predicate.0
            );
        }
        false
    }

    /// Apply disjoint PSO additions and deletions for this predicate. Both are
    /// sorted, and reference the same dictionary as the base. Additions may
    /// also reference new terms. Large deltas use the ordinary merged scan.
    pub fn patched(
        self: &Arc<Self>,
        mut adds: &[Triple],
        mut dels: &[Triple],
        check: &dyn Fn(),
    ) -> Option<Arc<Self>> {
        if adds.is_empty() && dels.is_empty() {
            return Some(self.clone());
        }
        let (inserted, deleted) = (adds.len(), dels.len());
        let edits = inserted.checked_add(deleted)?;
        let predicate = adds.first().or_else(|| dels.first())?[0];
        if !Self::patch_fits(predicate, edits) || self.patch.is_some() {
            return None;
        }
        check();
        let rows = self.rows.checked_sub(deleted)?.checked_add(inserted)?;
        for input in [adds, dels] {
            if input.first().is_some_and(|r| r[0] != predicate)
                || input
                    .windows(2)
                    .any(|pair| pair[0][0] != pair[1][0] || pair[0] >= pair[1])
            {
                return None;
            }
        }
        let mut builder = Builder::new(self.objects(), adds, edits, check);
        while let Some(subject) = adds
            .first()
            .into_iter()
            .chain(dels.first())
            .map(|r| r[1])
            .min()
        {
            let removed = take_run(&mut dels, subject);
            let added = take_run(&mut adds, subject);
            builder.splice(subject, self.base_run(subject), added, removed, check)?;
        }
        let changes = builder.finish();
        changes.trace(predicate, inserted, deleted);
        Some(Arc::new(Self {
            rows,
            layout: self.layout.clone(),
            patch: Some(changes),
        }))
    }
}
