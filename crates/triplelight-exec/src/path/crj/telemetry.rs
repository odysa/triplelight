//! Aggregate diagnostics never contain graph IDs. The separate, bounded
//! replay stream is for private tiny fixtures only and is off by default.
use super::index::Space;
use super::protocol::{Config, Counts, Mode, Pair, Proof};
use crate::{model::TermId, path::Walk};
use std::{fs::{File, OpenOptions}, io::{self, Write}, path::Path, time::Instant};

fn append(path: &Path) -> io::Result<File> {
    let mut options = OpenOptions::new();
    options.create(true).append(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    options.open(path)
}

struct Event {
    round: u64,
    pair: Pair,
    reverse: bool,
    k: u64,
    neighbor: Option<TermId>,
    exhausted: bool,
}

#[derive(Default)]
struct Tiny {
    events: Vec<Event>,
    decisions: Vec<(Pair, u64, Proof)>,
}

impl Tiny {
    fn write(&self, file: &Path, mode: Mode, plus: bool, inverse: bool, known: bool) -> io::Result<()> {
        let mut w = io::BufWriter::new(append(file)?);
        write!(w, "{{\"v\":1,\"strategy\":\"{}\",\"plus\":{plus},\"inverse\":{inverse},\"predicate_known\":{known},\"pairs\":[", mode.name())?;
        for (i, &((TermId(s), TermId(t)), _, _)) in self.decisions.iter().enumerate() {
            if i != 0 { w.write_all(b",")? }
            write!(w, "[{s},{t}]")?;
        }
        w.write_all(b"],\"zero\":[")?;
        let mut sep = "";
        for &((TermId(s), TermId(t)), _, proof) in &self.decisions {
            if let Proof::Zero(value) = proof {
                write!(w, "{sep}[{s},{t},{value}]")?;
                sep = ",";
            }
        }
        w.write_all(b"],\"events\":[")?;
        for (i, e) in self.events.iter().enumerate() {
            if i != 0 { w.write_all(b",")? }
            let (TermId(s), TermId(t)) = e.pair;
            let (side, root) = if e.reverse { ('r', t) } else { ('f', s) };
            write!(w, "[{},{s},{t},\"{side}\",{root},{},", e.round, e.k)?;
            match e.neighbor { Some(TermId(y)) => write!(w, "{y}")?, None => w.write_all(b"null")? }
            write!(w, ",{}]", e.exhausted)?;
        }
        w.write_all(b"],\"decisions\":[")?;
        sep = "";
        for zero in [true, false] {
            for &((TermId(s), TermId(t)), round, proof) in &self.decisions {
                if matches!(proof, Proof::Zero(_)) != zero { continue }
                write!(w, "{sep}[{round},{s},{t},\"{}\",{}]", proof.name(), proof.yes())?;
                sep = ",";
            }
        }
        w.write_all(b"]}\n")?;
        w.flush()
    }
}

#[derive(Default)]
pub(super) struct Meter {
    timed: bool,
    return_reuses: [u64; 2],
    pruned_edges: u64,
    rounds: u64,
    events: u64,
    seeks: u64,
    counts: u64,
    edges: u64,
    total_ns: u128,
    probe_ns: u128,
    trace: Option<Tiny>,
}

impl Meter {
    pub(super) fn new(cfg: &Config) -> Self {
        Self { timed: cfg.log.is_some(), trace: cfg.trace.as_ref().map(|_| Tiny::default()), ..Self::default() }
    }

    #[cfg(test)]
    pub(super) fn work(&self) -> (u64, u64, u64, u64) {
        (self.events, self.rounds, self.seeks, self.edges)
    }

    pub(super) fn begin(&self) -> Option<Instant> { self.timed.then(Instant::now) }

    pub(super) fn end(&mut self, started: Option<Instant>) {
        if let Some(t) = started { self.total_ns += t.elapsed().as_nanos() }
    }

    pub(super) fn probe<T>(&mut self, seek: bool, read: impl FnOnce() -> T) -> T {
        if seek { self.seeks += 1 } else { self.counts += 1 }
        let started = self.begin();
        let result = read();
        if let Some(t) = started { self.probe_ns += t.elapsed().as_nanos() }
        result
    }

    pub(super) fn return_event(&mut self, edge: bool) {
        self.events += 1;
        self.edges += u64::from(edge);
        // The v1 pair trace cannot express cross-root certificates.
        self.trace = None;
    }

    pub(super) fn pruned(&mut self) { self.pruned_edges += 1 }

    pub(super) fn return_reuse(&mut self, positive: bool) {
        self.return_reuses[usize::from(positive)] += 1;
    }

    pub(super) fn round(&mut self, space: &Space<'_>) {
        if self.rounds.is_multiple_of(256) { space.check() }
        self.rounds += 1;
    }

    pub(super) fn event(
        &mut self, pair: Pair, reverse: bool, k: u64, neighbor: Option<TermId>, exhausted: bool,
        space: &mut Space<'_>,
    ) -> Option<()> {
        self.events += 1;
        self.edges += u64::from(neighbor.is_some());
        if self.events > 65536 { self.trace = None }
        if let Some(t) = &mut self.trace {
            let n = t.events.len();
            if n == t.events.capacity() { space.grow(&mut t.events, (2 * n).max(4))? }
            t.events.push(Event { round: self.rounds, pair, reverse, k, neighbor, exhausted });
        }
        Some(())
    }

    pub(super) fn decide(&mut self, pair: Pair, proof: Proof, space: &mut Space<'_>) -> Option<()> {
        if let Some(t) = &mut self.trace {
            let n = t.decisions.len();
            if n == 4096 { self.trace = None; return Some(()) }
            if n == t.decisions.capacity() { space.grow(&mut t.decisions, (2 * n).max(4))? }
            let round = if matches!(proof, Proof::Zero(_)) { 0 } else { self.rounds };
            t.decisions.push((pair, round, proof));
        }
        Some(())
    }

    pub(super) fn report(&self, (cfg, mode): (&Config, Mode), walk: Option<&Walk>, rows: usize, cardinalities: Counts, reason: &str, peak: u64) {
        let fallback = matches!(reason, "capacity" | "policy");
        let eligible = fallback || matches!(reason, "eligible" | "observe_capacity" | "auto_hold");
        let plus = walk.is_some_and(|w| !w.zero);
        let inverse = walk.is_some_and(|w| w.reverse);
        let known = walk.is_some_and(|w| w.predicate.is_some());
        if let Some(path) = &cfg.log {
            let Counts { sources, targets, pairs } = cardinalities;
            let [gap_hits, walk_hits] = self.return_reuses;
            let pruned_edges = self.pruned_edges;
            let line = format!(
                "{{\"v\":1,\"strategy\":\"{}\",\"eligible\":{eligible},\"reason\":\"{reason}\",\"rows\":{rows},\
                 \"sources\":{sources},\"targets\":{targets},\"pairs\":{pairs},\"plus\":{plus},\"inverse\":{inverse},\
                 \"predicate_known\":{known},\"events\":{},\"seeks\":{},\"edges\":{},\"rounds\":{},\"scheduler_ns\":{},\
                 \"fallback\":{fallback},\"counts\":{},\"probe_ns\":{},\"peak_bytes\":{peak},\"pruned_edges\":{pruned_edges},\"gap_hits\":{gap_hits},\"walk_hits\":{walk_hits},\"trace_omitted\":{}}}\n",
                mode.name(), self.events, self.seeks, self.edges, self.rounds, self.total_ns.saturating_sub(self.probe_ns),
                self.counts, self.probe_ns, cfg.trace.is_some() && self.trace.is_none()
            );
            if let Err(e) = append(path).and_then(|mut f| f.write_all(line.as_bytes())) {
                eprintln!("TL_CRJ_LOG write failed: {e}");
            }
        }
        if !fallback && let (Some(path), Some(trace)) = (&cfg.trace, &self.trace)
            && let Err(e) = trace.write(path, mode, plus, inverse, known)
        {
            eprintln!("TL_CRJ_TRACE write failed: {e}");
        }
    }
}

impl Meter {
    /// The aggregate stream is safe to publish. Only explicit tracing
    /// of a small complete run also writes private keys and weights.
    pub(super) fn factor(&self, cfg: &Config, keys: [&[TermId]; 2], mass: [&[u64]; 2], [count,bulk,scanned]: [u64;3]) {
        if cfg.log.is_some() && let Some(file) = std::env::var_os("TL_CRJ_FACTOR_LOG")
            && let Err(e) = append(Path::new(&file)).and_then(|mut f|
                writeln!(f, "{{\"v\":1,\"count\":{count},\"bulk\":{bulk},\"scanned\":{scanned},\"sources\":{},\"targets\":{}}}", keys[0].len(), keys[1].len())) {
            eprintln!("TL_CRJ_FACTOR_LOG write failed: {e}");
        }
        if cfg.trace.is_none() || self.trace.is_none() { return }
        let Some(file) = std::env::var_os("TL_CRJ_TRACE_FACTORS") else { return };
        let write = || -> io::Result<()> {
            let mut w = io::BufWriter::new(append(Path::new(&file))?);
            write!(w,"{{\"count\":{count}")?;
            for (i,side) in ["source","target"].iter().enumerate() {
                write!(w,",\"{side}_ids\":[")?;
                let mut sep = "";
                for TermId(k) in keys[i] { write!(w,"{sep}{k}")?; sep = ","; }
                write!(w,"],\"{side}_weights\":{:?}",mass[i])?;
            }
            writeln!(w,"}}")?;
            w.flush()
        };
        if let Err(e) = write() { eprintln!("TL_CRJ_TRACE_FACTORS write failed: {e}"); }
    }
}
