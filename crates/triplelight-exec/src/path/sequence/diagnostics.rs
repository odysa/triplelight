//! Optional aggregate counters. No RDF IDs, path text or result cells.
use crate::plan_trace;
use std::{fs::OpenOptions, io::Write, path::PathBuf, sync::OnceLock, time::Instant};

pub(super) struct Diagnostics {
    trace: Option<plan_trace::Trace>,
    log: Option<(&'static PathBuf, Instant, String)>,
}

impl Diagnostics {
    pub(super) fn begin() -> Option<Self> {
        static LOG: OnceLock<Option<PathBuf>> = OnceLock::new();
        Self::start(&LOG, "TL_CRJ_CLOSED_LOG")
    }

    pub(super) fn open() -> Option<Self> {
        static LOG: OnceLock<Option<PathBuf>> = OnceLock::new();
        Self::start(&LOG, "TL_CRJ_OPEN_LOG")
    }

    pub(super) fn factor() -> Option<Self> {
        static LOG: OnceLock<Option<PathBuf>> = OnceLock::new();
        Self::start(&LOG, "TL_FACTOR_PATH_LOG")
    }

    fn start(log: &'static OnceLock<Option<PathBuf>>, key: &str) -> Option<Self> {
        let trace = plan_trace::enabled().then(|| plan_trace::Trace::new(&[], 1));
        let log = log
            .get_or_init(|| std::env::var_os(key).map(PathBuf::from))
            .as_ref()
            .map(|p| (p, Instant::now(), String::new()));
        (trace.is_some() || log.is_some()).then_some(Self { trace, log })
    }

    /// Only integer and boolean counters with statically named fields.
    pub(super) fn note(&mut self, name: &'static str, value: impl std::fmt::Display) {
        if let Some(trace) = self.trace.as_mut() {
            trace.note(name, &value);
        }
        if let Some((_, _, fields)) = self.log.as_mut() {
            use std::fmt::Write;
            write!(fields, ",\"{name}\":{value}").unwrap();
        }
    }

    pub(super) fn finish(self, strategy: &'static str, rows: usize) {
        if let Some(trace) = self.trace {
            trace.finish(strategy, rows);
        }
        if let Some((path, start, fields)) = self.log {
            let elapsed = start.elapsed().as_nanos();
            let body = format!(
                "{{\"v\":1,\"strategy\":\"{strategy}\",\"rows\":{rows},\"elapsed_ns\":{elapsed}{fields}}}\n"
            );
            let mut options = OpenOptions::new();
            options.create(true).append(true);
            #[cfg(unix)]
            {
                use std::os::unix::fs::OpenOptionsExt;
                options.mode(0o600);
            }
            if let Err(error) = options
                .open(path)
                .and_then(|mut f| f.write_all(body.as_bytes()))
            {
                eprintln!("property path diagnostics write failed: {error}");
            }
        }
    }
}
