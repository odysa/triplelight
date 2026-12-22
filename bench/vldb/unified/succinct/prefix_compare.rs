//! Independent strict-prefix comparator for unsigned A60/A63 images.
//! The physical order oracle enters only at the sink. The reader has no
//! access to expected lengths, visited predicates, edge keys or cut points.
#![deny(unsafe_op_in_unsafe_fn)]
#[path = "prefix_compare/clock.rs"]
mod clock;
#[path = "../contract.rs"]
pub mod contract;
#[path = "prefix_compare/input.rs"]
mod input;
#[path = "mod.rs"]
pub mod succinct;
#[cfg(test)]
#[path = "prefix_compare/tests.rs"]
mod tests;

use clock::Timer;
use contract::{Index, Order, Triple, Work};
use input::{census, Oracle, Request, BUFFER};
use std::fs::File;
use std::io::{self, BufReader};
use succinct::Relation;

const ARMS: &[(&str, &str)] = &[
    ("scalar", "off"),
    ("scalar", "prepaid"),
    ("scalar", "refund"),
    ("stream", "off"),
    ("stream", "prepaid"),
    ("stream", "refund"),
    #[cfg(feature = "rank_trace")]
    ("rank", "off"),
    #[cfg(feature = "rank_trace")]
    ("rank", "prepaid"),
    #[cfg(feature = "rank_trace")]
    ("rank", "refund"),
    #[cfg(feature = "ordinal_trace")]
    ("ordinal", "off"),
    #[cfg(feature = "ordinal_trace")]
    ("ordinal", "prepaid"),
    #[cfg(feature = "ordinal_trace")]
    ("ordinal", "refund"),
    #[cfg(feature = "ordinal_trace")]
    ("probe", "off"),
    #[cfg(feature = "ordinal_trace")]
    ("probe", "prepaid"),
    #[cfg(feature = "ordinal_trace")]
    ("probe", "refund"),
    #[cfg(feature = "ordinal_trace")]
    ("combined", "off"),
    #[cfg(feature = "ordinal_trace")]
    ("combined", "prepaid"),
    #[cfg(feature = "ordinal_trace")]
    ("combined", "refund"),
    #[cfg(feature = "ordinal_trace")]
    ("seeded", "off"),
    #[cfg(feature = "ordinal_trace")]
    ("seeded", "prepaid"),
    #[cfg(feature = "ordinal_trace")]
    ("seeded", "refund"),
];

fn invalid(why: impl Into<String>) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, why.into())
}

#[derive(Default, Debug, Clone, Copy, PartialEq, Eq)]
struct Receipt {
    w: Work,
    trace: [u64; 28],
}

struct Panel<'a> {
    index: &'a Relation,
    request: &'a Request,
    oracle: &'a Oracle,
    scratch: usize,
}

impl Panel<'_> {
    fn run(&self, limit: usize, arm: usize) -> io::Result<(Receipt, [u64; 2])> {
        let (source, window) = ARMS[arm];
        let order = self.request.order;
        let expected = self.oracle.page(limit);
        let exhaust = self.request.full && self.oracle.matches <= limit;
        let mut seen = 0;
        let mut mismatch = None;
        let mut w = Work::default();
        let timer = Timer::start(self.request.measure)?;
        let trace = self.index.prefix_probe(
            order,
            self.request.prefix.as_slice(),
            (source, window, self.scratch),
            &mut w,
            &mut |row| {
                let key = order.map(|field| row[field]);
                if Some(&key) != expected.get(seen) {
                    mismatch = Some(key);
                    return false;
                }
                seen += 1;
                exhaust || seen < expected.len()
            },
        );
        let elapsed = timer.elapsed()?;
        let trace = trace.ok_or_else(|| invalid("image or policy declined before emission"))?;
        if mismatch.is_some() || seen != expected.len() || w.decoded != seen as u64 {
            return Err(invalid(format!(
                "{source}/{window} limit {limit} row {seen}: expected {:?}, observed {:?}, decoded {}",
                expected.get(seen), mismatch, w.decoded,
            )));
        }
        Ok((Receipt { w, trace }, elapsed))
    }

    fn verify(&self, limit: usize, records: &[Receipt; ARMS.len()]) -> io::Result<(u64, u64)> {
        let (groups, predicates) = census(self.request.order, self.oracle.page(limit));
        let exhaustive = self.request.full && self.oracle.matches <= limit;
        for (arm, receipt) in records.iter().enumerate() {
            let Receipt { w, trace: t } = receipt;
            let base = &records[arm / 3 * 3];
            let spent = t[14] + t[23];
            let recovered = t[25];
            let floor = t[21];
            let ordinary = base.w.read_bytes;
            let source = ARMS[arm].0;
            if !matches!(source, "scalar" | "stream") {
                let scalar = &records[arm % 3];
                let through = matches!(source, "ordinal" | "combined" | "seeded")
                    && self.request.order[0] == 1
                    && self.request.prefix.is_none()
                    && groups != 0;
                if t[9] > scalar.trace[9]
                    || t[9] > w.read_bytes
                    || (!through && w.read_bytes - t[9] != scalar.w.read_bytes - scalar.trace[9])
                    || w.read_bytes * 4 > records[0].w.read_bytes * 5
                    || t[10] != u64::from(through)
                    || t[11] > t[10]
                    || t[6] > 31
                    || t[6] != 0 && !(through && source == "seeded")
                    || t[5] > t[4]
                    || t[4] > 2 * (t[3] + t[5]) + t[6]
                {
                    return Err(invalid(format!(
                        "rank ledger {:?} limit {limit}: {receipt:?}, scalar {scalar:?}",
                        ARMS[arm]
                    )));
                }
            }
            if t[0] > predicates
                || t[7] > self.scratch as u64
                || t[8] != groups
                || t[9] != base.trace[9]
                || t[9] > w.read_bytes
                || t[17] > t[16]
                || t[17] > t[18]
                || t[18] > w.decoded
                || t[16] > 2 * t[18]
                || (exhaustive && t[16] != t[17])
                || t[15] > t[13]
                || t[19] > 65536
                || t[19] > t[16]
                || t[23] > t[24]
                || recovered > floor
                || floor > ordinary
                || spent > recovered + floor / 4
                || w.read_bytes + recovered > ordinary + spent
                || w.read_bytes * 4 > ordinary * 5
                || w.sorted != 0
                || (w.decoded <= 64 && *w != base.w)
                || (ARMS[arm].1 != "refund" && recovered != 0)
                || (ARMS[arm].1 == "off" && (t[7] != 0 || t[16] != 0 || spent != 0))
            {
                return Err(invalid(format!(
                    "accounting failure {:?} limit {limit}: {receipt:?}, control {base:?}",
                    ARMS[arm],
                )));
            }
        }
        Ok((groups, predicates))
    }

    fn round(&self, slot: usize, pass: usize) -> io::Result<[Receipt; ARMS.len()]> {
        let limit = self.request.limits[slot];
        let mut records = [Receipt::default(); ARMS.len()];
        let mut times = [[0; 2]; ARMS.len()];
        let rotation = |i| (slot + if pass == 0 { i } else { ARMS.len() - i - 1 }) % ARMS.len();
        for i in 0..ARMS.len() {
            let arm = rotation(i);
            (records[arm], times[arm]) = self.run(limit, arm)?;
        }
        let (groups, predicates) = self.verify(limit, &records)?;
        for i in 0..ARMS.len() {
            let arm = rotation(i);
            let [elapsed, cpu] = times[arm];
            let Receipt { w, trace: t } = records[arm];
            let (source, window) = ARMS[arm];
            let extra = if matches!(source, "ordinal" | "probe" | "combined" | "seeded") {
                format!(
                    concat!(
                        r#","word_hits":{},"probe_words":{},"probe_hits":{},"#,
                        r#""initial_words":{},"continuous":{},"shared_slots":{}"#
                    ),
                    t[3], t[4], t[5], t[6], t[10], t[11]
                )
            } else {
                String::new()
            };
            println!(
                concat!(
                "{{\"type\":\"visit\",\"pass\":{},\"position\":{},\"limit\":{},",
                "\"source\":\"{}\",\"window\":\"{}\",\"rows\":{},\"groups\":{},\"predicates\":{},",
                "\"elapsed_ns\":{},\"cpu_ns\":{},\"read_bytes\":{},\"sorted\":{},\"buffered\":{},",
                "\"tracked_predicates\":{},\"initial_groups\":{},\"allocated_pages\":{},",
                "\"peak_bytes\":{},\"source_bytes\":{},\"plans\":{},\"plan_reads\":{},",
                "\"windows\":{},\"loaded\":{},\"consumed\":{},\"retained\":{},",
                "\"largest\":{},\"denied\":{},\"read_floor\":{},\"deferred\":{},",
                "\"load_reads\":{},\"load_bound\":{},\"recovered\":{},\"refused\":{}{}}}"
            ),
                pass,
                i,
                limit,
                source,
                window,
                w.decoded,
                groups,
                predicates,
                elapsed,
                cpu,
                w.read_bytes,
                w.sorted,
                w.buffered,
                t[0],
                t[1],
                t[2],
                t[7],
                t[9],
                t[13],
                t[14],
                t[15],
                t[16],
                t[17],
                t[18],
                t[19],
                t[20],
                t[21],
                t[22],
                t[23],
                t[24],
                t[25],
                t[26],
                extra
            );
        }
        Ok(records)
    }
}

fn main() -> io::Result<()> {
    let request = Request::parse(&std::env::args().skip(1).collect::<Vec<_>>())?;
    // Reject extra open-time structures outside the declared image model.
    for variable in [
        "TL_SUCCINCT_LIVE",
        "TL_SUCCINCT_ROUTING",
        "TL_SUCCINCT_ENVELOPE",
        "TL_SUCCINCT_PACKET",
    ] {
        if std::env::var_os(variable).is_some() {
            return Err(invalid(format!("unset {variable}")));
        }
    }
    let total = Timer::start(request.measure)?;
    let open = Timer::start(request.measure)?;
    let mut raw = File::open(&request.image)?;
    let len = raw.metadata()?.len();
    let budget = request.budget(len as usize)?;
    let db = Relation::open_reader(&mut raw, len as usize, budget.opener)?;
    let [open_ns, open_cpu] = open.elapsed()?;
    let size = db.size();
    if len != size.payload + size.navigation + size.replicas + size.framing
        || request.n as u64 != db.count(request.order, &[], &mut Work::default())
    {
        return Err(invalid(
            "image cardinality or byte tally disagrees with declaration",
        ));
    }
    let read = Timer::start(request.measure)?;
    let oracle = Oracle::load(
        &request,
        &mut BufReader::with_capacity(BUFFER, io::stdin().lock()),
    )?;
    let [read_ns, read_cpu] = read.elapsed()?;
    let fixed = request
        .prefix
        .map_or_else(|| "null".to_owned(), |p| p.to_string());
    let passes = if request.measure { 2 } else { 1 };
    println!(
        concat!(
            "{{\"type\":\"input\",\"order\":\"{}\",\"prefix\":{},\"full_reference\":{},",
            "\"measured\":{},\"passes\":{},\"distinct\":{},\"image_bytes\":{},",
            "\"payload\":{},\"navigation\":{},\"replicas\":{},\"framing\":{},",
            "\"grant\":{},\"scratch\":{},\"reference_reserve\":{},\"source_bytes\":{},",
            "\"matching_keys\":{},\"open_ns\":{},\"open_cpu_ns\":{},",
            "\"reference_ns\":{},\"reference_cpu_ns\":{}}}"
        ),
        request.name,
        fixed,
        request.full,
        request.measure,
        passes,
        request.n,
        len,
        size.payload,
        size.navigation,
        size.replicas,
        size.framing,
        request.grant,
        budget.scratch,
        budget.reference,
        request.source_count() * 24,
        oracle.matches,
        open_ns,
        open_cpu,
        read_ns,
        read_cpu
    );
    let panel = Panel {
        index: &db,
        request: &request,
        oracle: &oracle,
        scratch: budget.scratch,
    };
    let mut aggregate = 0u128;
    let mut peak = 0;
    for slot in 0..request.limits.len() {
        let forward = panel.round(slot, 0)?;
        for visit in &forward {
            aggregate += u128::from(visit.w.read_bytes) * passes as u128;
            peak = peak.max(visit.trace[7]);
        }
        if request.measure && panel.round(slot, 1)? != forward {
            return Err(invalid("physical work changed with policy order"));
        }
    }
    let [elapsed, cpu] = total.elapsed()?;
    let checks = request.limits.len() * ARMS.len() * passes;
    let input_bytes = len + request.source_count() as u64 * 24;
    println!(
        concat!(
            "{{\"type\":\"verified\",\"checks\":{},\"elapsed_ns\":{},\"cpu_ns\":{},",
            "\"input_bytes\":{},\"total_read_bytes\":{},\"peak_bytes\":{}}}"
        ),
        checks, elapsed, cpu, input_bytes, aggregate, peak
    );
    Ok(())
}
