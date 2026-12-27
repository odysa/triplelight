//! Per-query opt-in and counters for whole SELECTs over anchored chains.
//! An unsuccessful attempt never owns results across the fallback.
use super::{Interrupt, MemoryBudget};
use std::ffi::OsStr;
use std::sync::Mutex;

const PAID_PIVOTS: &str = "paid-pivots";

/// Only the guarded workers opt in. Historical TL_PHYSICAL records alone
/// have no effect. Other physical axes belong to their own consumers.
fn request_paid_pivots(
    activation: Option<&OsStr>,
    physical: Option<&OsStr>,
) -> Result<bool, &'static str> {
    let Some(request) = activation else {
        return Ok(false);
    };
    if request != PAID_PIVOTS {
        return Err("TL_MEMORY_CHAIN requires paid-pivots");
    }
    let mut axes = physical
        .and_then(OsStr::to_str)
        .unwrap_or_default()
        .split(',')
        .filter_map(|entry| {
            let (axis, value) = entry.split_once('=').unwrap_or((entry, ""));
            (axis.trim() == "chain").then_some((axis, value))
        });
    if axes.next() != Some(("chain", PAID_PIVOTS)) || axes.next().is_some() {
        return Err("TL_MEMORY_CHAIN requires exactly one chain=paid-pivots in TL_PHYSICAL");
    }
    Ok(true)
}

/// How to transport hidden intermediate bindings across chain cuts.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[non_exhaustive]
#[doc(hidden)]
pub enum ChainMode {
    /// Traverse once for each copy of an incoming binding.
    Replay,
    /// Traverse once for each distinct incoming term, carrying its weight.
    Weighted,
    /// Propagate up to 32 distinct incoming terms together.
    Masked,
    /// Keep same-length arrivals together in a synchronous BFS.
    Layered,
    /// Close the paid seed edges before continuing with a FIFO.
    ClosedFifo,
    /// Close the paid seed edges before continuing with BFS layers.
    ClosedLayered,
    /// Decide whether to close the sources after their first FIFO scans.
    PaidFifo,
    /// When closure wins, pivot only on reactivated sources.
    PaidHeads,
    /// Instead close the return relation and apply its columns.
    PaidReturns,
    /// Price both sparse matrices before choosing one.
    PaidPivots,
}

impl ChainMode {
    pub(crate) fn sparse(self) -> bool {
        matches!(self, Self::PaidHeads | Self::PaidReturns | Self::PaidPivots)
    }
    pub(crate) fn paid(self) -> bool {
        self == Self::PaidFifo || self.sparse()
    }
    pub(crate) fn contacts(self) -> bool {
        matches!(self, Self::ClosedFifo | Self::ClosedLayered) || self.paid()
    }
}

/// Last admitted chain attempt. Errors and cancellation abort the query.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[non_exhaustive]
#[doc(hidden)]
pub enum ChainOutcome {
    Complete,
    WorkLimit,
    RowLimit,
    Workspace,
    Overflow,
    Aborted,
}

/// Logical activity for the experiment only. Work counts the sum of
/// the fourteen following fields. Hash initialization is charged per block
/// of at most 64 slots. Staged rows are discarded unless complete.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[non_exhaustive]
#[doc(hidden)]
pub struct ChainReport {
    pub outcome: ChainOutcome,
    pub work: u64,
    pub lookups: u64,
    pub seeds: u64,
    pub seeks: u64,
    pub probes: u64,
    pub initialization: u64,
    pub arrivals: u64,
    pub reductions: u64,
    pub transfers: u64,
    pub rows: u64,
    /// Initial seed adjacency entries tested for a seed contact.
    pub seed_tests: u64,
    /// Initial slots, matrix cells and first-frontier mask operations.
    pub alias_work: u64,
    /// Unit-cost decisions to keep ordinary FIFO or to close the sources.
    pub raw_choices: u64,
    pub closed_choices: u64,
    /// Matrix selection decisions and paid incidence observations.
    pub price_work: u64,
    /// Distinct source bits sent back to a popped source, summed over
    /// decisions. An observation only, excluded from the work sum.
    pub returned: u64,
    /// Selected sparse matrices. These observations have no extra unit.
    pub head_matrices: u64,
    pub return_matrices: u64,
}

#[derive(Debug)]
pub(super) struct Policy {
    mode: ChainMode,
    work: u64,
    rows: u64,
    last: Mutex<Option<ChainReport>>,
}

impl MemoryBudget {
    /// Validate the worker's explicit request at startup. Only the constructor
    /// is shared across calls, never a budget, report or spill reservation.
    #[doc(hidden)]
    pub fn worker_chain_budget() -> Result<Option<fn(u64) -> Self>, &'static str> {
        if request_paid_pivots(
            std::env::var_os("TL_MEMORY_CHAIN").as_deref(),
            std::env::var_os("TL_PHYSICAL").as_deref(),
        )? {
            Ok(Some(Self::spilling_paid_pivots))
        } else {
            Ok(None)
        }
    }

    fn spilling_paid_pivots(bytes: u64) -> Self {
        Self::spilling(bytes).with_anchored_chain(ChainMode::PaidPivots, 1 << 26, 100_000)
    }

    /// Opt in to a bounded whole-SELECT chain attempt on this budget.
    /// Any resource refusal leaves the ordinary query in charge.
    #[doc(hidden)]
    #[must_use]
    pub fn with_anchored_chain(mut self, mode: ChainMode, work: u64, rows: u64) -> Self {
        self.chain = Some(Box::new(Policy {
            mode,
            work,
            rows,
            last: Mutex::new(None),
        }));
        self
    }

    /// Read the last finished attempt. Use a fresh budget for each request.
    #[doc(hidden)]
    pub fn anchored_chain_report(&self) -> Option<ChainReport> {
        *self
            .chain
            .as_ref()?
            .last
            .lock()
            .unwrap_or_else(|e| e.into_inner())
    }

    pub(crate) fn chain_enabled(&self) -> bool {
        self.chain.is_some()
    }

    pub(crate) fn begin_chain<'a>(
        &'a self,
        interrupt: Option<&'a Interrupt>,
    ) -> Option<Attempt<'a>> {
        Some(Attempt {
            policy: self.chain.as_ref()?,
            interrupt,
            report: ChainReport {
                outcome: ChainOutcome::Aborted,
                work: 0,
                lookups: 0,
                seeds: 0,
                seeks: 0,
                probes: 0,
                initialization: 0,
                arrivals: 0,
                reductions: 0,
                transfers: 0,
                rows: 0,
                seed_tests: 0,
                alias_work: 0,
                raw_choices: 0,
                closed_choices: 0,
                returned: 0,
                price_work: 0,
                head_matrices: 0,
                return_matrices: 0,
            },
        })
    }
}

pub(crate) enum Charge {
    Lookup,
    Seed,
    Seek,
    Probe,
    Initialize,
    Arrival,
    Reduce,
    Transfer,
    Row,
    SeedTest,
    Alias,
    Price,
    Choose { bits: u32, close: bool },
}

pub(crate) struct Attempt<'a> {
    policy: &'a Policy,
    interrupt: Option<&'a Interrupt>,
    report: ChainReport,
}

impl Attempt<'_> {
    pub(crate) fn mode(&self) -> ChainMode {
        self.policy.mode
    }

    /// Emit the paired diagnostic's aggregate fields from this finished
    /// attempt. The output count is supplied separately by the consumer.
    pub(crate) fn paid_pivot_notes(&self, mut note: impl FnMut(&str, &dyn std::fmt::Display)) {
        debug_assert_eq!(self.mode(), ChainMode::PaidPivots);
        let r = &self.report;
        note("mode", &PAID_PIVOTS);
        note("outcome", &format_args!("{:?}", r.outcome));
        note("work", &r.work);
        note("seeks", &r.seeks);
        note("probes", &r.probes);
        note("seeds", &r.seeds);
        note("arrivals", &r.arrivals);
        note("transfers", &r.transfers);
        note("staged_rows", &r.rows);
    }

    pub(crate) fn record_matrix(&mut self, heads: bool) {
        // At most one such observation per paid closure decision.
        if heads {
            self.report.head_matrices += 1;
        } else {
            self.report.return_matrices += 1;
        }
    }

    pub(crate) fn charge(&mut self, kind: Charge) -> Result<(), ChainOutcome> {
        let report = &mut self.report;
        if report.work.is_multiple_of(256)
            && let Some(stop) = self.interrupt
        {
            stop.check();
        }
        if report.work >= self.policy.work {
            return Err(ChainOutcome::WorkLimit);
        }
        let counter = match kind {
            Charge::Lookup => &mut report.lookups,
            Charge::Seed => &mut report.seeds,
            Charge::Seek => &mut report.seeks,
            Charge::Probe => &mut report.probes,
            Charge::Initialize => &mut report.initialization,
            Charge::Arrival => &mut report.arrivals,
            Charge::Reduce => &mut report.reductions,
            Charge::Transfer => &mut report.transfers,
            Charge::Row if report.rows >= self.policy.rows => return Err(ChainOutcome::RowLimit),
            Charge::Row => &mut report.rows,
            Charge::SeedTest => &mut report.seed_tests,
            Charge::Alias => &mut report.alias_work,
            Charge::Price => &mut report.price_work,
            Charge::Choose { bits, close } => {
                // These bits already paid a separate Seed unit per batch.
                report.returned += u64::from(bits);
                if close {
                    &mut report.closed_choices
                } else {
                    &mut report.raw_choices
                }
            }
        };
        *counter += 1;
        report.work += 1;
        Ok(())
    }

    pub(crate) fn finish<T>(&mut self, result: Result<T, ChainOutcome>) -> Option<T> {
        if let Some(stop) = self.interrupt {
            stop.check();
        }
        self.report.outcome = result
            .as_ref()
            .err()
            .copied()
            .unwrap_or(ChainOutcome::Complete);
        result.ok()
    }
}

impl Drop for Attempt<'_> {
    fn drop(&mut self) {
        *self.policy.last.lock().unwrap_or_else(|e| e.into_inner()) = Some(self.report);
    }
}

#[test]
fn worker_chain_requires_a_matching_request() {
    let enabled = Some(OsStr::new("paid-pivots"));
    let legacy = OsStr::new("chain=paid-pivots,product=anchors,sip=auto");
    assert!(!request_paid_pivots(None, Some(legacy)).unwrap());
    assert!(request_paid_pivots(Some(OsStr::new("masked")), Some(legacy)).is_err());
    assert!(request_paid_pivots(enabled, None).is_err());
    for invalid in [
        "product=anchors",
        "chain=off",
        "chain=paid-terminal",
        "subchain=paid-pivots",
        "chain=paid-pivots,chain=paid-pivots",
        "chain=paid-pivots, chain=off",
    ] {
        assert!(request_paid_pivots(enabled, Some(OsStr::new(invalid))).is_err());
    }

    assert!(request_paid_pivots(enabled, Some(legacy)).unwrap());
}

#[test]
fn worker_chain_meters_each_request_separately() {
    let first = MemoryBudget::spilling_paid_pivots(4096);
    let second = MemoryBudget::spilling_paid_pivots(4096);
    let mut attempt = first.begin_chain(None).unwrap();
    assert_eq!(attempt.mode(), ChainMode::PaidPivots);
    attempt.charge(Charge::Seed).unwrap();
    assert_eq!(attempt.finish(Ok(())), Some(()));
    drop(attempt);
    assert_eq!(first.anchored_chain_report().unwrap().seeds, 1);
    assert!(second.anchored_chain_report().is_none());
    assert!(!MemoryBudget::spilling(4096).chain_enabled());
}
