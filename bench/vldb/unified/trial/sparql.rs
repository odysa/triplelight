//! Execute SPARQL after the native order files have been excluded. Record
//! eager open and the compulsory identity pass outside query clocks.
use super::{invalid, stats};
use bridge::{Bridge, Limits};
use production::contract::Index;
use serde::Deserialize;
use serde_json::json;
use std::fs::{self, File};
use std::io::{self, BufWriter};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Config {
    terms: PathBuf,
    receipt: PathBuf,
    startup: PathBuf,
    memory_mib: u64,
    timeout_ms: u64,
    worker: Worker,
}

#[derive(Deserialize)]
#[serde(tag = "surface", rename_all = "lowercase", deny_unknown_fields)]
enum Worker {
    Http {
        port: u16,
    },
    Embedded {
        mode: Mode,
        max_rows: usize,
        max_bytes: usize,
        trace: Option<PathBuf>,
    },
}

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Mode {
    Ids,
    Owned,
}

pub(super) fn start<T: Index + Send + Sync + 'static>(
    input: &Path,
    config: &Path,
) -> io::Result<()> {
    let params: Config = serde_json::from_slice(&fs::read(config)?)?;
    let timeout = Duration::from_millis(params.timeout_ms);
    if timeout.is_zero() || Instant::now().checked_add(timeout).is_none() {
        return Err(invalid("invalid query timeout"));
    }
    let memory_bytes = params
        .memory_mib
        .checked_mul(1 << 20)
        .filter(|v| *v > 0)
        .ok_or_else(|| invalid("invalid query memory"))?;
    let receipt = serde_json::from_slice(&fs::read(&params.receipt)?)?;
    let start = Instant::now();
    let index = T::open(&fs::read(input)?)?;
    let open_ns = start.elapsed().as_nanos();
    let size = stats(&index);
    let start = Instant::now();
    let snapshot = Bridge::open(index, params.terms, &receipt)?;
    let verify_ns = start.elapsed().as_nanos();
    let windows = std::env::var_os("TL_RELATION_WINDOW");
    let snapshot = match windows.as_deref() {
        None => snapshot,
        Some(policy) if policy == "tiny" => snapshot.with_windows(bridge::Windows::Tiny),
        Some(policy) if policy == "wide" => snapshot.with_windows(bridge::Windows::Wide),
        Some(policy) if policy == "adaptive" => snapshot.with_windows(bridge::Windows::Adaptive),
        _ => return Err(invalid("unknown retained window")),
    };
    let work = snapshot.startup();
    let record = json!({
        "format":"relation-worker-v1", "window":windows.as_deref().and_then(|s| s.to_str()), "engine":snapshot.name(), "size":size,
        "open_ns":open_ns, "verify_ns":verify_ns, "rows":snapshot.rows(),
        "metered":snapshot.metered(), "startup":{"decoded":work.decoded, "read_bytes":work.read_bytes,
        "buffered":work.buffered, "sorted":work.sorted}
    });
    serde_json::to_writer(File::create_new(params.startup)?, &record)?;
    match params.worker {
        Worker::Http { port } => bridge::serve(snapshot, port, timeout, params.memory_mib),
        Worker::Embedded {
            mode,
            max_rows,
            max_bytes,
            trace,
        } => {
            if max_rows == 0 || max_bytes == 0 {
                return Err(invalid("empty result budget"));
            }
            let limits = Limits {
                timeout,
                memory_bytes,
                max_rows,
                max_bytes,
            };
            let input = io::stdin().lock();
            let output = BufWriter::new(io::stdout().lock());
            let trace = trace.map(File::create_new).transpose()?;
            match (mode, trace) {
                (Mode::Ids, None) => bridge::run_ids(&snapshot, &limits, input, output),
                (Mode::Owned, None) => bridge::run_owned(&snapshot, &limits, input, output),
                (Mode::Ids, Some(file)) => bridge::run_ids_measured(
                    &snapshot.with_diagnostics(),
                    &limits,
                    input,
                    output,
                    file,
                ),
                (Mode::Owned, Some(file)) => bridge::run_owned_measured(
                    &snapshot.with_diagnostics(),
                    &limits,
                    input,
                    output,
                    file,
                ),
            }
        }
    }
}
