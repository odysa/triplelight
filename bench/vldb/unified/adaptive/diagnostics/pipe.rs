//! Consume a complete, externally counted production snapshot without an
//! intermediate triple file. Construction and the six scans are separate
//! processes, each receiving a fresh, checked native-order traversal.
use super::{rows, Archive, File, Plan, Policy, Query, Strategy, Traffic, BUFFER};
use crate::{
    contract::{Order, Size, ORDERS},
    paged,
};
use std::{
    io::{self, BufRead, BufReader, BufWriter, Read, Seek, Write},
    time::Instant,
};

const WIDTH: usize = 256;

/// Match the file-source profiles with the exact source count.
#[derive(Clone, Copy)]
enum Layout {
    Grid,
    OccurStrict,
}

fn build(read: impl BufRead, mut sink: impl Write, count: u64, layout: Layout) -> io::Result<Size> {
    if let Layout::OccurStrict = layout {
        return paged::deferred(
            rows(read),
            &mut sink,
            WIDTH,
            Plan::Known(count),
            Some(0),
            Strategy::Occurrences,
        );
    }
    let policy = Policy {
        strategy: Strategy::Anchors,
        ..Policy::default()
    };
    paged::grid(
        rows(read),
        &mut sink,
        WIDTH,
        Plan::Known(count),
        policy,
        |_, _, _| 1,
    )
}

fn check(
    read: impl BufRead,
    image: impl Read + Seek,
    count: u64,
    order: Order,
) -> io::Result<Traffic> {
    let mut stats = Traffic::default();
    let mut file = Archive::open(image, &mut stats)?;
    let mut expected = rows(read);
    let mut seen = 0_u64;
    let mut last = None;
    let mut error = None;
    let q = Query::new(order, &[], 0, None)?;
    file.buffered(q, WIDTH, &mut stats, &mut |row| {
        let key = order.map(|i| row[i]);
        match expected.next() {
            Some(Ok(r)) if key == r && seen < count && last.is_none_or(|prior| prior < key) => {
                seen += 1;
                last = Some(key);
                return true;
            }
            Some(Err(e)) => error = Some(e),
            _ => error = Some(io::Error::other(format!("ordered rows differ at {seen}"))),
        }
        false
    })?;
    if let Some(e) = error {
        return Err(e);
    }
    if seen != count || expected.next().transpose()?.is_some() {
        return Err(io::Error::other(format!(
            "stream length mismatch after {seen}"
        )));
    }
    Ok(stats)
}

pub(crate) fn native(path: &str, action: &str, count: u64) -> io::Result<()> {
    let source = BufReader::with_capacity(BUFFER, io::stdin().lock());
    let start = Instant::now();
    let layout = match action {
        "build" => Some(Layout::Grid),
        "occurstrict256" => Some(Layout::OccurStrict),
        _ => None,
    };
    if let Some(layout) = layout {
        let mut writer = BufWriter::with_capacity(BUFFER, File::create_new(path)?);
        let Size {
            framing,
            payload,
            navigation,
            replicas,
        } = build(source, &mut writer, count, layout)?;
        writer.flush()?;
        writer.get_ref().sync_data()?;
        let elapsed = start.elapsed().as_nanos();
        let bytes = writer.get_ref().metadata()?.len();
        if bytes != framing + payload + navigation + replicas {
            return Err(io::Error::other("incomplete image"));
        }
        println!(
            r#"{{"mode":"{action}","rows":{count},"width":{WIDTH},"ns":{elapsed},"bytes":{bytes},"payload":{payload},"navigation":{navigation},"replicas":{replicas},"framing":{framing}}}"#
        );
    } else {
        let order = match action {
            "spo" => ORDERS[0],
            "sop" => ORDERS[1],
            "pso" => ORDERS[2],
            "pos" => ORDERS[3],
            "osp" => ORDERS[4],
            "ops" => ORDERS[5],
            _ => {
                return Err(io::Error::other(
                    "expected a native builder or one permutation",
                ))
            }
        };
        let file = File::open(path)?;
        let bytes = file.metadata()?.len();
        let t = check(source, file, count, order)?;
        let elapsed = start.elapsed().as_nanos();
        let Traffic {
            directory,
            images,
            leaves,
            local,
            schedule,
            ..
        } = t;
        let crate::contract::Work {
            read_bytes,
            decoded,
            buffered,
            sorted,
        } = local;
        let paged::Schedule {
            peak_heads,
            peak_rows,
            peak_queue_bytes,
            reopened,
            repeated_bytes,
            projection,
            ..
        } = schedule;
        let pages = projection.pages;
        let page_bytes = projection.bytes;
        let page_ids = projection.ids;
        let peak_labels = projection.peak;
        if directory + images != bytes + repeated_bytes || page_bytes > directory {
            return Err(io::Error::other("read accounting mismatch"));
        }
        println!(
            r#"{{"mode":"{action}","rows":{count},"width":{WIDTH},"ns":{elapsed},"bytes":{bytes},"directory":{directory},"images":{images},"leaves":{leaves},"read_bytes":{read_bytes},"decoded":{decoded},"buffered":{buffered},"sorted":{sorted},"peak_heads":{peak_heads},"peak_rows":{peak_rows},"peak_queue_bytes":{peak_queue_bytes},"reopened":{reopened},"repeated_bytes":{repeated_bytes},"pages":{pages},"page_bytes":{page_bytes},"page_ids":{page_ids},"peak_labels":{peak_labels}}}"#
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::contract::Triple;
    use std::io::Cursor;

    fn encode(rows: &[Triple]) -> Vec<u8> {
        rows.iter()
            .flatten()
            .flat_map(|v| v.to_le_bytes())
            .collect()
    }

    #[test]
    fn native_columns_cross_strips_and_reject_splices() -> io::Result<()> {
        for layout in [Layout::Grid, Layout::OccurStrict] {
            compare_all(layout)?;
        }
        Ok(())
    }

    fn compare_all(layout: Layout) -> io::Result<()> {
        let mut rows: Vec<_> = (0..3_017)
            .map(|i| [i / 7, 1 + i % 7, u64::MAX - (i * 19) % 97])
            .collect();
        let spo = encode(&rows);
        let count = rows.len() as u64;
        let mut file = Vec::new();
        let size = build(&spo[..], &mut file, count, layout)?;
        assert_eq!(
            size.payload + size.navigation + size.replicas + size.framing,
            file.len() as u64
        );
        for order in ORDERS {
            let mut keys: Vec<_> = rows.iter().map(|row| order.map(|i| row[i])).collect();
            keys.sort_unstable();
            let mut data = encode(&keys);
            let t = check(&data[..], Cursor::new(&file), count, order)?;
            assert_eq!(
                t.directory + t.images,
                file.len() as u64 + t.schedule.repeated_bytes
            );
            assert!(t.leaves > 1);
            for n in [count - 1, count + 1] {
                assert!(check(&data[..], Cursor::new(&file), n, order).is_err());
            }
            for cut in [1, 24] {
                assert!(
                    check(&data[..data.len() - cut], Cursor::new(&file), count, order).is_err()
                );
            }
            data[24] ^= 1;
            assert!(check(&data[..], Cursor::new(&file), count, order).is_err());
        }
        for n in [count - 1, count + 1] {
            assert!(build(&spo[..], io::sink(), n, layout).is_err());
        }
        rows[WIDTH] = rows[WIDTH - 1];
        assert!(build(&encode(&rows)[..], io::sink(), count, layout).is_err());
        Ok(())
    }
}
