//! Selective disk requests and their separate raw-sort oracle.
use super::{finish, Digest, Meter, Traffic, Triple, ORDERS};
use crate::{
    contract::Order,
    paged::{Archive, Query},
};
use std::{
    fs::{self, File},
    io,
    time::Instant,
};

struct Probe {
    order: Order,
    kind: &'static str,
    key: Triple,
}

impl Probe {
    fn bounds(&self) -> (&[u64], u64, Option<u64>) {
        match self.kind {
            "seek" => (&self.key[..1], self.key[1], None),
            "pair" => (&self.key[..2], 0, None),
            "unit" => (&self.key[..2], self.key[2], self.key[2].checked_add(1)),
            _ => (&self.key, 0, None),
        }
    }

    fn reference(&self, rows: &[Triple]) -> Digest {
        let (prefix, lo, hi) = self.bounds();
        let mut lower = [0; 3];
        lower[..prefix.len()].copy_from_slice(prefix);
        if prefix.len() < 3 {
            lower[prefix.len()] = lo;
        }
        let first = rows.partition_point(|row| self.order.map(|i| row[i]) < lower);
        let mut digest = Digest::default();
        for row in &rows[first..] {
            let k = self.order.map(|i| row[i]);
            if !k.starts_with(prefix) || hi.is_some_and(|end| k[prefix.len()] >= end) {
                break;
            }
            digest.row(*row);
            if self.kind == "seek" {
                break;
            }
        }
        digest
    }

    fn scan(&self, image: &str, batch: usize, ordered: bool) -> io::Result<(Digest, String)> {
        let (prefix, lo, hi) = self.bounds();
        let request = Query::new(self.order, prefix, lo, hi)?;
        let mut meter = Meter {
            file: File::open(image)?,
            bytes: 0,
            reads: 0,
            seeks: 0,
        };
        let mut t = Traffic::default();
        t.schedule.traversal = ordered.then(Default::default);
        let mut d = Digest::default();
        let mut previous = None;
        let clock = Instant::now();
        let mut archive = Archive::open(&mut meter, &mut t)?;
        archive.buffered(request, batch, &mut t, &mut |row| {
            let key = self.order.map(|i| row[i]);
            assert!(previous.is_none_or(|last| last < key));
            previous = Some(key);
            d.row(row);
            self.kind != "seek"
        })?;
        let ns = clock.elapsed().as_nanos();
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
            schedule: s,
            local: w,
            ..
        } = t;
        assert_eq!(bytes, directory + images);
        assert_eq!(seeks, leaves + s.directory_calls);
        assert_eq!(s.reopened, 0);
        let extra = super::projection(&s) + &super::traversal(&s);
        let work = format!(
            r#","ns":{ns},"bytes":{bytes},"reads":{reads},"seeks":{seeks},"directory":{directory},"images":{images},"leaves":{leaves},"decoded":{},"local_read_bytes":{},"buffered":{},"sorted":{},"peak_heads":{},"peak_pending_rows":{},"peak_queue_bytes":{}{extra}"#,
            w.decoded,
            w.read_bytes,
            w.buffered,
            w.sorted,
            s.peak_heads,
            s.peak_rows,
            s.peak_queue_bytes
        );
        Ok((d, work))
    }
}

fn walk(
    trace: &str,
    rank: usize,
    mut run: impl FnMut(&Probe) -> io::Result<(Digest, String)>,
) -> io::Result<()> {
    let order = ORDERS[rank];
    let data = fs::read(trace)?;
    let (samples, tail) = data.as_chunks::<32>();
    assert!(!samples.is_empty() && tail.is_empty());
    for (sample, raw) in samples.iter().enumerate() {
        let [s, p, o, absent] =
            std::array::from_fn(|i| u64::from_le_bytes(raw[8 * i..8 * i + 8].try_into().unwrap()));
        for kind in ["hit", "miss", "pair", "unit", "seek"] {
            let key = order.map(|i| [s, p, if kind == "miss" { absent } else { o }][i]);
            let task = Probe { order, kind, key };
            let (answer, extra) = run(&task)?;
            let rows = answer.count;
            let hash = finish(answer);
            match kind {
                "miss" => assert_eq!(rows, 0),
                "pair" => assert!(rows > 0),
                _ => assert_eq!(rows, 1),
            }
            println!(
                r#"{{"order":{rank},"sample":{sample},"kind":"{kind}","rows":{rows},"hash":{hash}{extra}}}"#
            );
        }
    }
    Ok(())
}

pub(super) fn answers(trace: &str, rank: usize, rows: &[Triple]) -> io::Result<()> {
    walk(trace, rank, |task| {
        Ok((task.reference(rows), String::new()))
    })
}

pub(crate) fn probe(image: &str, batch: usize, trace: &str, ordered: bool) -> io::Result<()> {
    for rank in 0..6 {
        walk(trace, rank, |task| task.scan(image, batch, ordered))?;
    }
    Ok(())
}
