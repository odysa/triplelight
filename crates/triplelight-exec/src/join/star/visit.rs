//! Two passes over common roots. Absence certificates last one pass.
//! The two passes reuse the same prepaid storage probes. A leaf stream is opened only during final projection.
use super::*;
use crate::{MemoryBudget, Reservation, limits::over_budget, storage::Probe};

struct Read<'a, S: ?Sized> {
    graph: &'a S,
    check: &'a dyn Fn(),
    work: &'a mut Counters,
    prepared: u16,
    readers: [Option<Box<dyn Probe + 'a>>; MAX_ATOMS],
    next: [Option<TermId>; MAX_ATOMS],
    _held: Reservation<'a>,
}

impl<'a, S: Snapshot + ?Sized> Read<'a, S> {
    // One cursor per unique physical source. The box and its internal
    // state are charged before opening it. Backend page caches, transient
    // storage scratch and the fixed-size stack plan are separate.
    fn new(
        graph: &'a S,
        check: &'a dyn Fn(),
        work: &'a mut Counters,
        sources: &[Source],
        budget: &'a MemoryBudget,
    ) -> Self {
        // On a partial open, locals drop in reverse declaration order.
        let mut held = budget.try_charge(0).unwrap_or_else(|e| over_budget(e));
        let mut readers = std::array::from_fn(|_| None);
        for (i, src) in sources.iter().enumerate() {
            if src.predicate == UNBOUND {
                continue;
            }
            check();
            readers[i] = Some(
                graph
                    .try_probe(src.order, &mut |bytes| {
                        // A backend may do work before requesting admission.
                        check();
                        let charge = (bytes as u64)
                            .checked_add(size_of::<Box<dyn Probe>>() as u64)
                            .and_then(|n| n.checked_add(held.bytes()))
                            .unwrap_or_else(|| budget.oversized_workspace());
                        held.try_resize(charge).unwrap_or_else(|e| over_budget(e));
                        true
                    })
                    .unwrap_or_else(|| invalid()),
            );
        }
        Self {
            graph,
            check,
            work,
            readers,
            prepared: 0,
            next: [Some(UNBOUND); MAX_ATOMS],
            _held: held,
        }
    }

    fn open(&mut self, i: usize, src: Source) {
        if self.prepared & (1 << i) == 0 {
            read(self.graph.prepare_predicate(src.predicate, self.check));
            self.prepared |= 1 << i;
        }
    }

    fn seek(&mut self, i: usize, src: Source, target: TermId) -> Option<TermId> {
        self.open(i, src);
        let (keys, len) = src.prefix();
        self.work.seeks += 1;
        let key = read(self.readers[i].as_mut().unwrap().seek(&keys[..len], target))?;
        if key < target {
            invalid()
        }
        Some(key)
    }

    // None is exhausted. A remembered successor above the current root
    // proves the whole gap empty without touching an index or a cursor.
    fn degree(&mut self, i: usize, src: Source, key: TermId, gap: bool) -> u64 {
        if src.predicate == UNBOUND {
            return 0;
        }
        if gap {
            if self.next[i].is_some_and(|k| k < key) {
                self.next[i] = self.seek(i, src, key);
            } else {
                self.work.gaps += 1;
            }
            if self.next[i] != Some(key) {
                return 0;
            }
            if src.fixed != UNBOUND {
                return 1;
            }
        }
        self.open(i, src);
        self.work.counts += 1;
        let reader = self.readers[i].as_mut().unwrap();
        let n = if src.fixed == UNBOUND {
            read(reader.count(&[src.predicate, key]))
        } else {
            read(reader.count(&[src.predicate, src.fixed, key]))
        };
        if (gap && n == 0) || (src.fixed != UNBOUND && n > 1) {
            invalid()
        }
        n
    }
    // Drive the mandatory posting and own all seek, count and gap
    // semantics here. Only qualified roots reach the bag arithmetic.
    fn roots(
        &mut self,
        sources: &[Source],
        required: u16,
        driver: usize,
        gaps: bool,
        mut root: impl FnMut(&mut Self, TermId, &[u64; MAX_ATOMS]) -> Result<(), ()>,
    ) -> Result<(), ()> {
        self.next.fill(Some(UNBOUND));
        let mut target = TermId(1);
        loop {
            (self.check)();
            let Some(key) = self.seek(driver, sources[driver], target) else {
                break;
            };
            self.work.roots += 1;
            let mut n = [0; MAX_ATOMS];
            let mut qualified = true;
            for (i, src) in sources.iter().copied().enumerate() {
                (self.check)();
                let size = if i == driver && src.fixed != UNBOUND {
                    1
                } else {
                    self.degree(i, src, key, i != driver && gaps)
                };
                if size == 0 && required & (1 << i) != 0 {
                    if i == driver {
                        invalid()
                    }
                    qualified = false;
                    break;
                }
                n[i] = size;
            }
            if qualified {
                self.work.qualified += 1;
                root(self, key, &n)?;
            }
            let Some(next) = key.0.checked_add(1) else {
                break;
            };
            target = TermId(next);
        }
        Ok(())
    }

    // Storage order and degrees must agree even when there is no
    // projected column for the root. Never convert errors to padding.
    fn leaves(
        &mut self,
        i: usize,
        prefix: [TermId; 2],
        count: usize,
        mut emit: impl FnMut(usize, TermId),
    ) {
        (self.check)();
        self.work.visits += 1;
        let mut last = UNBOUND;
        let mut j = 0;
        read(self.readers[i].as_mut().unwrap().visit(&prefix, &mut |id| {
            if j >= count || id <= last {
                invalid()
            }
            last = id;
            emit(j, id);
            j += 1;
        }));
        if j != count {
            invalid()
        }
        self.work.leaves += j as u64;
    }
}

struct Block {
    key: TermId,
    // Degrees count independent variables even for equal physical sources.
    degree: [usize; MAX_ATOMS],
    padded: u16,
    rows: usize,
}

impl Plan {
    fn driver(
        &self,
        graph: &(impl Snapshot + ?Sized),
        check: &dyn Fn(),
        work: &mut Counters,
    ) -> Option<usize> {
        let mut best = None;
        for (i, src) in self.sources[..self.size].iter().enumerate() {
            if self.required & (1 << i) == 0 {
                continue;
            }
            check();
            if src.predicate == UNBOUND {
                return None;
            }
            let (keys, len) = src.prefix();
            if len == 2 {
                read(graph.prepare_predicate(src.predicate, check));
            }
            work.counts += 1;
            let n = read(graph.count(src.order, &keys[..len]));
            if n == 0 {
                return None;
            }
            if best.is_none_or(|(_, cost)| n < cost) {
                best = Some((i, n));
            }
        }
        best.map(|(i, _)| i)
    }

    // Finish testing every group before multiplying. A huge nonempty
    // posting followed by a missing sibling contributes one padded row.
    fn block(&self, key: TermId, n: &[u64; MAX_ATOMS], room: usize) -> Result<Block, ()> {
        let roles = &self.roles[..self.len];
        let mut padded = 0;
        for role in roles {
            if n[role.source] == 0 {
                padded |= 1 << role.group;
            }
        }
        let mut degree = [1; MAX_ATOMS];
        let mut rows = 1usize;
        for (i, role) in roles.iter().enumerate() {
            if padded & (1 << role.group) == 0 {
                degree[i] = usize::try_from(n[role.source]).map_err(|_| ())?;
                rows = rows.checked_mul(degree[i]).ok_or(())?;
            }
        }
        if rows > room {
            return Err(());
        }
        Ok(Block {
            key,
            degree,
            padded,
            rows,
        })
    }

    fn walk<S: Snapshot + ?Sized>(
        &self,
        r: &mut Read<'_, S>,
        driver: usize,
        limit: usize,
        mut out: Option<&mut [TermId]>,
    ) -> Result<usize, ()> {
        let mut rows = 0;
        r.roots(
            &self.sources[..self.size],
            self.required,
            driver,
            self.mode.gap(),
            |read, key, n| {
                let block = self.block(key, n, limit - rows)?;
                if let Some(ids) = out.as_deref_mut() {
                    let from = rows * self.width;
                    self.emit(read, &block, &mut ids[from..from + block.rows * self.width]);
                }
                rows += block.rows;
                Ok(())
            },
        )?;
        Ok(rows)
    }

    fn emit<S: Snapshot + ?Sized>(&self, r: &mut Read<'_, S>, b: &Block, out: &mut [TermId]) {
        if let Some(center) = self.center {
            for (row, slots) in out.chunks_exact_mut(self.width).enumerate() {
                if row % 512 == 0 {
                    (r.check)();
                }
                slots[center] = b.key;
            }
        }
        // A physical list is decoded once. Its j-th ID supplies a run of
        // stride[i] cells each time the digit for role i reaches j.
        let mut users = [0u16; MAX_ATOMS];
        let mut stride = [0; MAX_ATOMS];
        let mut remaining = b.rows;
        for (i, role) in self.roles[..self.len].iter().enumerate() {
            remaining /= b.degree[i];
            if role.column.is_some() && b.padded & (1 << role.group) == 0 {
                stride[i] = remaining;
                users[role.source] |= 1 << i;
            }
        }
        let mut writes = 0usize;
        for (src, &mask) in users[..self.size].iter().enumerate() {
            if mask == 0 {
                continue;
            }
            let count = b.degree[mask.trailing_zeros() as usize];
            let check = r.check;
            r.leaves(src, [self.sources[src].predicate, b.key], count, |j, id| {
                let mut choices = mask;
                while choices != 0 {
                    let i = choices.trailing_zeros() as usize;
                    choices &= choices - 1;
                    let col = self.roles[i].column.unwrap();
                    let run = stride[i];
                    for start in (j * run..b.rows).step_by(count * run) {
                        for row in start..start + run {
                            if writes.is_multiple_of(512) {
                                check();
                            }
                            out[row * self.width + col] = id;
                            writes += 1;
                        }
                    }
                }
            });
        }
    }

    pub(super) fn run<S: Snapshot + ?Sized>(
        &self,
        graph: &S,
        vars: &[Variable],
        budget: &MemoryBudget,
        check: &dyn Fn(),
        work: &mut Counters,
    ) -> IdSolutions {
        // Dictionary lookups during compilation may have crossed a deadline.
        check();
        // Each cloned Variable owns its UTF-8 name as well as its String header.
        let names = vars
            .iter()
            .try_fold(size_of_val(vars) as u64, |bytes, v| {
                bytes.checked_add(v.as_str().len() as u64)
            })
            .unwrap_or_else(|| budget.oversized_workspace());
        // IDs outlive the reader on both success and failure. Keep one
        // reservation for the answer until the complete value transfers.
        let mut answer = budget.try_charge(names).unwrap_or_else(|e| over_budget(e));
        let mut ids = Vec::new();
        let mut rows = 0;
        if let Some(driver) = self.driver(graph, check, work) {
            let mut reader = Read::new(graph, check, work, &self.sources[..self.size], budget);
            let row_bytes = (self.width * size_of::<TermId>()) as u64;
            let fit = usize::try_from(budget.available() / row_bytes).unwrap_or(usize::MAX);
            let count = self.walk(&mut reader, driver, fit, None);
            check();
            rows = count.unwrap_or_else(|()| budget.oversized_workspace());
            let cells = rows
                .checked_mul(self.width)
                .unwrap_or_else(|| budget.oversized_workspace());
            // The row bound used available bytes after charging names.
            answer
                .try_resize(names + rows as u64 * row_bytes)
                .unwrap_or_else(|e| over_budget(e));
            ids.try_reserve_exact(cells)
                .unwrap_or_else(|_| budget.oversized_workspace());
            while ids.len() < cells {
                check();
                ids.resize(ids.len().saturating_add(8192).min(cells), UNBOUND);
            }
            if rows > 0 {
                let n = self.walk(&mut reader, driver, rows, Some(&mut ids));
                if n != Ok(rows) {
                    invalid()
                }
            }
        }
        IdSolutions {
            rows,
            ids,
            vars: vars.to_vec(),
            scratch: Default::default(),
        }
    }
}
