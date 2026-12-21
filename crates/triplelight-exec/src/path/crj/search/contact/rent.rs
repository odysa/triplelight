//! Pay for a ranked suffix only after the linked retirement scan has
//! already spent enough calls to fund a linear index. Decisions use
//! information revealed by the online traversals, never a graph peek.
use super::Plan;
use std::fmt::Write;

#[derive(Default, Clone, Copy, PartialEq, Eq)]
enum State {
    #[default]
    Prelude,
    Small,
    Forecast,
    Watching,
    Tail,
    Upgrade,
    Denied,
}

#[derive(Default)]
pub(super) struct Decision {
    state: State,
    restore: Option<Plan>,
    upper: u64,
    axes: u64,
    columns: usize,
    rows: usize,
    calls: u64,
    events: u64,
    remaining: u64,
    request: u64,
    refund: u64,
}

impl Decision {
    /// Forecast counts only cells outside the immutable first-hit union.
    pub(super) fn exposure(&mut self, exceptions: usize) {
        self.upper += exceptions as u64;
    }

    pub(super) fn start(
        &mut self,
        plan: Plan,
        m: usize,
        n: usize,
        live: usize,
        events: u64,
    ) -> Plan {
        self.axes = (m + n) as u64;
        self.columns = live;
        self.events = events;
        self.remaining = m as u64 * live as u64;
        self.restore = match plan {
            Plan::Replay => Some(Plan::Paid),
            Plan::Restore | Plan::Recover => Some(Plan::Full),
            _ => None,
        };
        self.state = if plan != Plan::Forecast {
            State::Watching
        } else if self.upper > self.axes.saturating_add(events) {
            State::Forecast
        } else {
            State::Small
        };
        if self.ranked() {
            Plan::Switch
        } else if plan == Plan::Recover {
            Plan::Compact
        } else {
            Plan::Retire
        }
    }

    pub(super) fn recall(&self) -> Option<(Plan, usize)> {
        self.restore.map(|plan| (plan, self.columns))
    }

    pub(super) fn watching(&self) -> bool {
        self.state == State::Watching
    }

    pub(super) fn ranked(&self) -> bool {
        matches!(self.state, State::Forecast | State::Upgrade)
    }

    /// Trigger on the first completed row exceeding the work bound.
    /// At most one row of n visits can overshoot it. The remaining
    /// rectangle shrinks monotonically and the bound can only increase.
    pub(super) fn consider(
        &mut self,
        rows: usize,
        next: usize,
        closed: u64,
        calls: usize,
        events: u64,
    ) -> Option<usize> {
        debug_assert!(self.watching());
        let live = self.columns - closed as usize;
        self.rows = next;
        self.calls = calls as u64;
        self.events = events;
        self.remaining = (rows - next) as u64 * live as u64;
        let threshold = events.saturating_add(self.axes);
        if self.calls <= threshold {
            return None;
        }
        if self.remaining <= threshold {
            self.state = State::Tail;
            return None;
        }
        Some(live)
    }

    pub(super) fn request(&mut self, bytes: u64) {
        self.request = bytes;
        self.state = State::Denied;
    }

    pub(super) fn upgrade(&mut self, refund: u64) {
        self.refund = refund;
        self.state = State::Upgrade;
    }

    pub(super) fn record(&self, out: &mut String) {
        let state = match self.state {
            State::Prelude => "prelude",
            State::Small => "small",
            State::Forecast => "forecast",
            State::Watching => "retained",
            State::Tail => "tail",
            State::Upgrade => "upgrade",
            State::Denied => "denied",
        };
        write!(out,r#","rent_state":"{state}","rent_upper":{},"rent_axes":{},"rent_rows":{},"rent_calls":{}"#,
               self.upper,self.axes,self.rows,self.calls).unwrap();
        write!(
            out,
            r#","rent_events":{},"rent_remaining":{},"rent_request":{},"rent_refund":{}"#,
            self.events, self.remaining, self.request, self.refund
        )
        .unwrap();
    }
}
