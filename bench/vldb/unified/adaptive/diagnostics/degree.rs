//! One fresh file handle per two-leg query. The baseline scans each
//! predicate separately and materializes the two run-length summaries.
use super::{finish, projection, Digest, Meter};
use crate::paged::{degree_join, Archive, DegreePlan, DegreeStats, Query, Traffic};
use std::{
    fs::{self, File},
    io,
    time::Instant,
};

#[derive(Default)]
struct Answer {
    digest: Digest,
    prior: Option<u64>,
    stats: DegreeStats,
}

impl Answer {
    fn add(&mut self, id: u64, [a, b]: [u64; 2]) {
        assert!(self.prior.is_none_or(|x| x < id));
        assert!(a > 0 || b > 0);
        self.prior = Some(id);
        self.digest.row([id, a, b]);
        self.stats.rows[0] += a;
        self.stats.rows[1] += b;
        self.stats.common += u64::from(a > 0 && b > 0);
        self.stats.joined += u128::from(a) * u128::from(b);
    }

    fn scans(
        &mut self,
        archive: &mut Archive<&mut Meter>,
        legs: [(u64, bool); 2],
        cap: usize,
        t: &mut Traffic,
    ) -> io::Result<usize> {
        let mut lists: [Vec<(u64, u64)>; 2] = Default::default();
        for (out, (p, rev)) in lists.iter_mut().zip(legs) {
            let side = 2 * usize::from(rev);
            let prefix = [p];
            let q = Query::new([1, side, 2 - side], &prefix, 0, None)?;
            archive.buffered(q, cap, t, &mut |row| {
                let id = row[side];
                if let Some(last) = out.last_mut().filter(|pair| pair.0 == id) {
                    last.1 += 1;
                } else {
                    out.push((id, 1));
                }
                true
            })?;
            t.local.buffered += out.len() as u64;
        }
        let bytes = lists
            .iter()
            .map(|v| v.capacity() * size_of::<(u64, u64)>())
            .sum();
        let [mut a, mut b] = lists.map(|v| v.into_iter().peekable());
        while let Some(id) = a
            .peek()
            .into_iter()
            .chain(b.peek())
            .map(|&(id, _)| id)
            .min()
        {
            let [left, right] =
                [&mut a, &mut b].map(|r| r.next_if(|v| v.0 == id).map_or(0, |v| v.1));
            self.add(id, [left, right]);
        }
        Ok(bytes)
    }

    fn report(self, work: DegreeStats) -> String {
        let Self { digest, stats, .. } = self;
        let DegreeStats {
            rows,
            joined,
            common,
            descriptor_rows,
            owner_rows,
            matrix_rows,
            separated,
            coalesced,
            natural,
        } = work;
        let crate::adaptive::Natural {
            parts,
            events,
            peer_rows,
            target_rows,
            ignored,
            lists,
            runs,
            active_runs,
            refills,
            copies,
            literal_reads,
            keys,
            matches,
            duels,
            packed_reads,
            cache_reads,
            peak_bytes,
            local,
            tables,
            grouping,
        } = natural;
        assert_eq!(
            (stats.rows, stats.common, stats.joined),
            (rows, common, joined)
        );
        let count = digest.count;
        let hash = finish(digest);
        format!(
            r#""rows":{rows:?},"joined":{joined},"common":{common},"keys":{count},"hash":{hash},"descriptor_rows":{descriptor_rows},"owner_rows":{owner_rows},"matrix_rows":{matrix_rows},"separated":{separated},"coalesced":{coalesced},"run_parts":{parts},"run_events":{events},"peer_rows":{peer_rows},"target_rows":{target_rows},"unselected_rows":{ignored},"adjacency_lists":{lists},"natural_runs":{runs},"active_runs":{active_runs},"refills":{refills},"copies":{copies},"literal_reads":{literal_reads},"run_keys":{keys},"matches":{matches},"duels":{duels},"packed_reads":{packed_reads},"cache_reads":{cache_reads},"peak_run_bytes":{peak_bytes},"run_private_fields":{},"run_private_bytes":{},"run_private_ids":{},"run_private_literals":{},"run_private_keys":{},"grouping":"{grouping:?}","table_parts":{},"table_rows":{},"table_bins":{},"table_keys":{},"table_writes":{},"table_replayed":{},"table_provisional":{},"table_replay_reads":{},"table_avoided":{}"#,
            local.fields,
            local.bytes,
            local.ids,
            local.literals,
            local.keys,
            tables.parts,
            tables.rows,
            tables.bins,
            tables.keys,
            tables.writes,
            tables.replayed,
            tables.provisional,
            tables.replay_reads,
            tables.avoided,
        )
    }
}

pub(crate) fn probe(path: &str, mode: &str, cap: usize, trace: &str) -> io::Result<()> {
    let plan = match mode {
        "rows" => None,
        "separate" => Some(DegreePlan::Separate),
        "once" => Some(DegreePlan::Once),
        "overlap" => Some(DegreePlan::Overlap),
        "infer" => Some(DegreePlan::Infer),
        "natural" => Some(DegreePlan::Natural),
        "histogram" => Some(DegreePlan::Grouped(crate::adaptive::Grouping::Histogram)),
        "static" => Some(DegreePlan::Grouped(crate::adaptive::Grouping::Static)),
        "adaptive" => Some(DegreePlan::Grouped(crate::adaptive::Grouping::Adaptive)),
        _ => {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "unknown degree execution",
            ))
        }
    };
    let packet = fs::read(trace)?;
    let (records, tail) = packet.as_chunks::<24>();
    assert!(cap > 0 && !records.is_empty() && tail.is_empty());
    for (sample, raw) in records.iter().enumerate() {
        let [p, q, bits] =
            std::array::from_fn(|i| u64::from_le_bytes(raw[8 * i..8 * i + 8].try_into().unwrap()));
        assert!(bits < 4);
        let legs = [(p, bits & 1 != 0), (q, bits & 2 != 0)];
        let mut meter = Meter {
            file: File::open(path)?,
            bytes: 0,
            reads: 0,
            seeks: 0,
        };
        let mut t = Traffic::default();
        let mut answer = Answer::default();
        let start = Instant::now();
        let mut archive = Archive::open(&mut meter, &mut t)?;
        let (bill, materialized) = if let Some(plan) = plan {
            let work = degree_join(&mut archive, legs, plan, &mut t, |id, mass| {
                answer.add(id, mass)
            })?;
            assert_eq!(
                work.rows.iter().copied().map(u128::from).sum::<u128>(),
                work.descriptor_rows + work.owner_rows + work.matrix_rows
            );
            (work, 0)
        } else {
            let bytes = answer.scans(&mut archive, legs, cap, &mut t)?;
            let ref_work = DegreeStats {
                rows: answer.stats.rows,
                joined: answer.stats.joined,
                common: answer.stats.common,
                ..DegreeStats::default()
            };
            (ref_work, bytes)
        };
        let ns = start.elapsed().as_nanos();
        let summary = answer.report(bill);
        let Meter {
            bytes,
            reads,
            seeks,
            ..
        } = meter;
        let Traffic {
            directory,
            images,
            leaves,
            parts,
            local: w,
            schedule: a,
        } = t;
        assert_eq!(bytes, directory + images);
        assert_eq!(seeks, a.directory_calls + leaves);
        let extra = projection(&a);
        println!(
            r#"{{"sample":{sample},"predicates":[{p},{q}],"bits":{bits},{summary},"ns":{ns},"bytes":{bytes},"reads":{reads},"seeks":{seeks},"directory":{directory},"images":{images},"leaves":{leaves},"parts":{parts},"materialized":{materialized},"decoded":{},"local_read_bytes":{},"buffered":{},"sorted":{},"peak_heads":{},"peak_slots":{},"peak_pairs":{},"peak_queue_bytes":{}{extra}}}"#,
            w.decoded,
            w.read_bytes,
            w.buffered,
            w.sorted,
            a.peak_heads,
            a.peak_rows,
            a.peak_marginal_pairs,
            a.peak_queue_bytes
        )
    }
    Ok(())
}
