//! The untimed prefix collector reads one private append range after each
//! serialized request. Publish the outcome of that append in the public
//! dispatch. A declined batch or a partial proof has no range to publish.
use super::{Config, Meter, Mode, Publication, Space};

pub(super) fn enabled(cfg: &Config) -> bool {
    cfg.trace.is_some()
        && cfg.replay.is_none()
        && matches!(cfg.mode, Mode::Paired | Mode::Meeting)
        && std::env::var_os("TL_CRJ_STRIP").is_none()
}

impl Meter {
    pub(super) fn expanded_report(
        &self,
        cfg: &Config,
        mode: Mode,
        flags: [bool; 3],
        pairs: usize,
        reason: &str,
        space: Option<&mut Space<'_>>,
    ) -> Option<&'static str> {
        if enabled(cfg) && cfg.mode == mode && self.cap.is_none() {
            Some(self.record(cfg, flags, pairs, reason, space))
        } else {
            None
        }
    }

    fn record(
        &self,
        cfg: &Config,
        flags: [bool; 3],
        pairs: usize,
        reason: &str,
        space: Option<&mut Space<'_>>,
    ) -> &'static str {
        if reason != "eligible" {
            return "declined";
        }
        let Some(tape) = &self.trace else {
            return self.trace_limit.unwrap_or("omitted");
        };
        if tape.events.len() as u64 != self.events || tape.decisions.len() != pairs {
            return "incomplete";
        }
        let Some(space) = space else {
            return "incomplete";
        };
        match tape.write(cfg, cfg.mode.name(), flags, None, space) {
            Publication::Omitted => "omitted",
            Publication::Complete => "complete",
            Publication::Failed => "write_error",
        }
    }
}
