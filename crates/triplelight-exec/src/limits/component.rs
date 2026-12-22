//! Work, reason and space observations for a single optional component
//! check. A fresh budget reports no check on an unsupported shape.
use super::MemoryBudget;
use std::sync::Mutex;

/// Opt-in batching for the leading step of an eligible sequence.
/// Widths are clamped to the nonempty fixed-spoke range at execution.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[non_exhaustive]
#[doc(hidden)]
pub enum ComponentFlow {
    /// Charge every count in each visited cyclic group.
    Scalar { width: usize },
    /// Seek every posting in the group and take its farthest gap.
    Aligned { width: usize },
    /// Expose all postings except the prior winner when eligible.
    Omit,
    /// Reproducible seeded realization of the conditional exposure rule.
    Calibrated { seed: u64 },
}

/// Outcome of the most recently finished component check on a budget.
/// Only `Empty` may bypass the ordinary SELECT evaluator.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[non_exhaustive]
#[doc(hidden)]
pub enum ComponentOutcome {
    Empty,
    Witness,
    UnknownTerm,
    VertexLimit,
    WorkLimit,
    Workspace,
    Aborted,
}

/// Diagnostic units belong to the speculative check only, never the
/// fallback. A step is one dictionary lookup, index seek, exact prefix
/// count, visited-set slot probe or 64-word initialization block.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[non_exhaustive]
#[doc(hidden)]
pub struct ComponentReport {
    pub outcome: ComponentOutcome,
    pub vertices: u64,
    pub frontier_bytes: u64,
    pub flow_bytes: u64,
    pub batches: u64,
    pub omissions: u64,
    pub work: u64,
    pub lookups: u64,
    pub closure_seeks: u64,
    pub leading_seeks: u64,
    pub spoke_seeks: u64,
    pub counts: u64,
    pub probes: u64,
    /// Subsets of probes under the linear frontier. Migrations also
    /// count toward relinks and are never charged a second time.
    pub candidates: u64,
    pub relinks: u64,
    pub migrations: u64,
    /// Extra non-anchor owner reads and segment directory inspections
    /// in FIFO-window mode. Report separately from storage work.
    pub window_reads: u64,
    pub window_directory: u64,
    pub initialization: u64,
}

#[derive(Debug)]
pub(super) struct Policy {
    vertices: usize,
    work: u64,
    align: bool,
    flow: Option<(usize, ComponentFlow)>,
    linear: bool,
    window: bool,
    last: Mutex<Option<ComponentReport>>,
}

impl MemoryBudget {
    /// Try proving an independent mandatory component empty. The vertex
    /// bound includes the anchor and is clamped to 2^20 (under 24 MiB).
    /// The ordinary query budget still applies. In align mode seek across
    /// fixed-spoke gaps instead of enumerating all leading-edge centers.
    /// Any incomplete proof leaves the original evaluation in charge.
    #[doc(hidden)]
    #[must_use]
    pub fn with_component_guard(self, vertices: usize, work: u64, align: bool) -> Self {
        self.component_policy(vertices, work, align, None)
    }

    /// Batch up to 16 known closure vertices on a leading-edge sequence.
    /// A non-sequence still uses the scalar component check. The gate
    /// and the fallback contract are the same as [Self::with_component_guard].
    #[doc(hidden)]
    #[must_use]
    pub fn with_component_flow(
        self,
        vertices: usize,
        work: u64,
        batch: usize,
        mode: ComponentFlow,
    ) -> Self {
        self.component_policy(vertices, work, false, Some((batch.clamp(1, 16), mode)))
    }

    fn component_policy(
        mut self,
        vertices: usize,
        work: u64,
        align: bool,
        flow: Option<(usize, ComponentFlow)>,
    ) -> Self {
        self.component = Some(Box::new(Policy {
            vertices: vertices.min(1 << 20),
            work,
            align,
            flow,
            linear: false,
            window: false,
            last: Mutex::new(None),
        }));
        self
    }

    /// Use segmented linear hashing for the already configured component
    /// check. Apply after selecting a guard or flow policy. Does not enable
    /// a check on its own.
    #[doc(hidden)]
    #[must_use]
    pub fn with_component_linear_frontier(mut self) -> Self {
        if let Some(policy) = &mut self.component {
            policy.linear = true;
        }
        self
    }

    /// Recover cursor owners directly from retained FIFO segments.
    /// Apply after configuring a batched flow. A serial guard ignores it.
    #[doc(hidden)]
    #[must_use]
    pub fn with_component_window(mut self) -> Self {
        if let Some(policy) = &mut self.component {
            policy.window = true;
        }
        self
    }

    pub(crate) fn linear_frontier(&self) -> bool {
        self.component.as_ref().is_some_and(|p| p.linear)
    }

    /// Last completed or aborted check. Use a fresh budget per query.
    #[doc(hidden)]
    pub fn component_report(&self) -> Option<ComponentReport> {
        *self
            .component
            .as_ref()?
            .last
            .lock()
            .unwrap_or_else(|p| p.into_inner())
    }

    pub(crate) fn checks_component(&self) -> bool {
        self.component.is_some()
    }

    pub(crate) fn component_attempt(&self) -> Option<Attempt<'_>> {
        Some(Attempt {
            policy: self.component.as_deref()?,
            report: ComponentReport {
                outcome: ComponentOutcome::Aborted,
                vertices: 0,
                frontier_bytes: 0,
                flow_bytes: 0,
                batches: 0,
                omissions: 0,
                work: 0,
                lookups: 0,
                closure_seeks: 0,
                leading_seeks: 0,
                spoke_seeks: 0,
                counts: 0,
                probes: 0,
                candidates: 0,
                relinks: 0,
                migrations: 0,
                window_reads: 0,
                window_directory: 0,
                initialization: 0,
            },
        })
    }
}

pub(crate) enum Step {
    Lookup,
    Closure,
    Leading,
    Spoke,
    Count,
    Slot,
    Candidate,
    Relink,
    Initialize,
}

pub(crate) struct Attempt<'a> {
    policy: &'a Policy,
    report: ComponentReport,
}

impl Attempt<'_> {
    pub(crate) fn flow(&self) -> Option<(usize, ComponentFlow)> {
        self.policy.flow
    }

    pub(crate) fn allocated_flow(&mut self, bytes: u64) {
        self.report.flow_bytes = bytes;
    }

    pub(crate) fn batch(&mut self) {
        // At most one nonempty batch per discovered vertex.
        self.report.batches += 1;
    }

    pub(crate) fn omit(&mut self) {
        // Each omission follows at least one distinct paid spoke seek.
        self.report.omissions += 1;
    }

    pub(crate) fn window(&self) -> bool {
        self.policy.window
    }

    pub(crate) fn directory(&mut self) {
        // Each nonempty window consumes at least one vertex. At most
        // eighteen segments and one terminating check per window.
        self.report.window_directory += 1;
    }

    pub(crate) fn replay(&mut self) {
        // Each fetch directly precedes a charged leading or closure
        // seek. One final cutoff is covered by earlier lookups.
        self.report.window_reads += 1;
    }

    pub(crate) fn aligned(&self) -> bool {
        self.policy.align
    }

    pub(crate) fn vertex_limit(&self) -> usize {
        self.policy.vertices
    }

    pub(crate) fn add_vertex(&mut self) -> Result<(), ComponentOutcome> {
        if self.report.vertices >= self.policy.vertices as u64 {
            return Err(ComponentOutcome::VertexLimit);
        }
        self.report.vertices += 1;
        Ok(())
    }

    pub(crate) fn allocated(&mut self, bytes: u64) {
        self.report.frontier_bytes += bytes;
    }

    pub(crate) fn step(&mut self, kind: Step) -> Result<(), ComponentOutcome> {
        // Each field is bounded by total work. Test before incrementing
        // even at the maximum representable quota.
        if self.report.work >= self.policy.work {
            return Err(ComponentOutcome::WorkLimit);
        }
        self.report.work += 1;
        let field = match kind {
            Step::Lookup => &mut self.report.lookups,
            Step::Closure => &mut self.report.closure_seeks,
            Step::Leading => &mut self.report.leading_seeks,
            Step::Spoke => &mut self.report.spoke_seeks,
            Step::Count => &mut self.report.counts,
            Step::Slot => &mut self.report.probes,
            Step::Candidate => {
                self.report.candidates += 1;
                &mut self.report.probes
            }
            Step::Relink => {
                self.report.relinks += 1;
                &mut self.report.probes
            }
            Step::Initialize => &mut self.report.initialization,
        };
        *field += 1;
        Ok(())
    }

    pub(crate) fn migrated(&mut self) {
        // At most one migration per charged split inspection.
        self.report.migrations += 1;
    }

    pub(crate) fn finish(mut self, outcome: ComponentOutcome) {
        self.report.outcome = outcome;
    }
}

impl Drop for Attempt<'_> {
    fn drop(&mut self) {
        // Publish once, including an aborted probe on unwinding.
        *self.policy.last.lock().unwrap_or_else(|p| p.into_inner()) = Some(self.report);
    }
}
