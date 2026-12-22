//! Dedicated file-source probe. The construction timer includes input
//! reads. Exact verification consumes a second pass after serialization.
use crate::{
    adaptive::{Coalescing, Compression, Policy, Relation, Strategy},
    contract::{Index, Triple, Work, ORDERS},
    paged::{self, Archive, Plan, Query, Traffic},
};
use std::{
    fs::File,
    io::{self, BufRead, BufReader, BufWriter, Read, Write},
    time::Instant,
};

#[path = "pipe.rs"]
mod pipe;
pub(super) use pipe::native;

const BUFFER: usize = 64 * 1024;

fn rows(mut file: impl BufRead) -> impl Iterator<Item = io::Result<Triple>> {
    let mut ended = false;
    std::iter::from_fn(move || {
        if ended {
            return None;
        }
        let mut raw = [0u8; 24];
        match file.fill_buf() {
            Ok([]) => return None,
            Err(e) => {
                ended = true;
                return Some(Err(e));
            }
            Ok(_) => {}
        }
        if let Err(e) = file.read_exact(&mut raw) {
            ended = true;
            return Some(Err(e));
        }
        Some(Ok(std::array::from_fn(|i| {
            u64::from_le_bytes(raw[8 * i..8 * i + 8].try_into().unwrap())
        })))
    })
}

/// Optional one-price or four-price prefix on the occurrence layouts.
/// A leading c restricts the weighted optimizer to cyclic placements.
/// A leading r, p or u adds a fifth price per byte on local arms.
/// A leading z, x or y sets a minimum-byte policy with four prices.
/// A leading l, e or b admits a private alphabet on labels, events or both.
fn physical(cap: &str) -> io::Result<(&str, Strategy)> {
    let invalid = || {
        io::Error::new(
            io::ErrorKind::InvalidInput,
            "invalid occurrence layout, mode or prices",
        )
    };
    let Some((raw, arm)) = cap.split_once('@') else {
        return Ok((cap, Strategy::Occurrences));
    };
    if !arm.starts_with("occur") {
        return Err(invalid());
    }
    if !raw.contains('+') {
        let price = raw.parse::<u16>().map_err(|_| invalid())?;
        return Ok((
            arm,
            if price == 0 {
                Strategy::Occurrences
            } else {
                Strategy::Turned(price)
            },
        ));
    }
    let cyclic_only = raw.starts_with('c');
    let mode = match raw.as_bytes().first() {
        Some(b'r') => Some(Coalescing::Joint),
        Some(b'p') => Some(Coalescing::AfterPlacement),
        Some(b'u') => Some(Coalescing::Unpacked),
        _ => None,
    };
    let storage = match raw.as_bytes().first() {
        Some(b'z') => Some(Compression::MinBytes),
        Some(b'x') => Some(Compression::MaxRepeats),
        Some(b'y') => Some(Compression::KeepOwner),
        Some(b'l') => Some(Compression::PrivateLabels),
        Some(b'e') => Some(Compression::PrivateEvents),
        Some(b'b') => Some(Compression::PrivateBoth),
        _ => None,
    };
    let tagged = cyclic_only || mode.is_some() || storage.is_some();
    let mut tokens = raw[usize::from(tagged)..].split('+');
    let mut prices = [0; 4];
    for price in &mut prices {
        *price = tokens
            .next()
            .ok_or_else(invalid)?
            .parse()
            .map_err(|_| invalid())?;
    }
    let policy = if let Some(mode) = mode {
        if !arm.starts_with("occurrences") {
            return Err(invalid());
        }
        let fee = tokens
            .next()
            .ok_or_else(invalid)?
            .parse()
            .map_err(|_| invalid())?;
        Strategy::Coalesced { prices, fee, mode }
    } else if let Some(policy) = storage {
        let selection = Strategy::Minimum { prices, policy };
        if selection.local_only() && !arm.starts_with("occurrences") {
            return Err(invalid());
        }
        selection
    } else {
        Strategy::Prefixes {
            prices,
            cyclic_only,
        }
    };
    if tokens.next().is_some() {
        return Err(invalid());
    }
    Ok((arm, policy))
}

fn screening(input: &str) -> io::Result<(&str, Option<paged::Screening>)> {
    use paged::Screening;
    let Some((tag, fields)) = input.split_once('~') else {
        return Ok((input, None));
    };
    let mode = match tag {
        "one" => Screening::One,
        "axes" => Screening::Axes,
        "joint" => Screening::Joint,
        "best" => Screening::Best,
        _ => {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "unknown directory policy",
            ))
        }
    };
    Ok((fields, Some(mode)))
}

pub(super) fn probe(data: &str, cap: &str, scratch: &str, output: &str) -> io::Result<()> {
    let (cap, screen) = screening(cap)?;
    let (cap, placement) = physical(cap)?;
    if screen.is_some()
        && !matches!(
            placement,
            Strategy::Minimum {
                policy: Compression::PrivateBoth,
                ..
            }
        )
    {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "directory requires both local supports",
        ));
    }
    let mut estimate = paged::Estimate::default();
    let mut scratch = File::create_new(scratch)?;
    let mut run = String::new();
    let (turn_price, prefix_prices, cyclic_only) = match placement {
        Strategy::Coalesced { prices, fee, mode } => {
            run = format!(r#","run_fee":{fee},"run_mode":"{mode:?}""#);
            (0, format!("{prices:?}"), false)
        }
        Strategy::Minimum { prices, policy } => {
            run = format!(r#","compression":"{policy:?}""#);
            (0, format!("{prices:?}"), false)
        }
        Strategy::Turned(price) => (price, "null".to_string(), false),
        Strategy::Prefixes {
            prices,
            cyclic_only,
        } => (0, format!("{prices:?}"), cyclic_only),
        _ => (0, "null".to_string(), false),
    };
    let full = cap == "loaded";
    let schedule = [
        "auto",
        "online",
        "monge",
        "rolling",
        "elastic",
        "dynamic",
        "overlap",
        "sliding",
        "solo",
        "pooled",
        "streamed",
        "late",
        "strict",
        "priced",
        "positions",
        "products",
        "aligned",
        "maplate",
        "mapstrict",
        "repaired",
        "occurrences",
        "occurlate",
        "occurstrict",
        "occurpriced",
        "fixlate",
        "fixstrict",
    ]
    .into_iter()
    .find_map(|name| cap.strip_prefix(name).map(|k| (name, k)));
    let (limit, factor) = if let Some(grid) = cap.strip_prefix("grid") {
        let (k, r) = grid.split_once('x').expect("grid KxR");
        (
            k.parse::<usize>().expect("strip rows"),
            Some(r.parse::<usize>().expect("slice count")),
        )
    } else if let Some((_, width)) = schedule {
        (width.parse::<usize>().expect("strip rows"), None)
    } else if full {
        (0, None)
    } else {
        (
            cap.trim_start_matches("pages")
                .parse::<usize>()
                .expect("input row cap"),
            None,
        )
    };
    let clock = Instant::now();
    let file = File::open(data)?;
    let bytes = file.metadata()?.len();
    let mode = schedule.map_or("fixed", |(name, _)| name);
    let policy = Policy {
        strategy: match mode {
            "positions" => Strategy::Positions,
            "products" => Strategy::Products,
            "aligned" | "maplate" | "mapstrict" => Strategy::Aligned,
            "repaired" | "fixlate" | "fixstrict" => Strategy::Repaired,
            "occurrences" | "occurlate" | "occurstrict" | "occurpriced" => placement,
            _ => Strategy::Anchors,
        },
        ..Policy::default()
    };
    let n = bytes / 24;
    let plan = match mode {
        "occurrences" | "occurlate" | "occurstrict" | "occurpriced" | "auto" | "solo"
        | "pooled" | "late" | "strict" | "priced" | "positions" | "products" | "aligned"
        | "maplate" | "mapstrict" | "repaired" | "fixlate" | "fixstrict" => Some(Plan::Known(n)),
        "online" | "streamed" => Some(Plan::Online),
        "monge" => Some(Plan::Bounded(Some(n))),
        "rolling" => Some(Plan::Bounded(None)),
        "elastic" => Some(Plan::Elastic(Some(n))),
        "dynamic" => Some(Plan::Elastic(None)),
        "overlap" => Some(Plan::Overlap(Some(n))),
        "sliding" => Some(Plan::Overlap(None)),
        _ => factor.map(Plan::Fixed),
    };
    let group = match mode {
        "solo" => Some(1),
        "pooled" | "streamed" => Some(64),
        _ => None,
    };
    let deferred = match mode {
        "late" | "maplate" | "fixlate" | "occurlate" => Some(None),
        "strict" | "mapstrict" | "fixstrict" | "occurstrict" => Some(Some(0)),
        "priced" | "occurpriced" => Some(Some(64)),
        _ => None,
    };
    let mut count = 0u64;
    let source = rows(BufReader::with_capacity(BUFFER, file)).inspect(|_| count += 1);
    let (index, size, build, write) = if plan.is_some() || cap.starts_with("pages") {
        let mut sink = BufWriter::with_capacity(BUFFER, File::create_new(output)?);
        let size = if let Some(r) = plan {
            if let Some(selection) = screen {
                paged::screened(
                    source,
                    &mut sink,
                    limit,
                    r,
                    policy,
                    selection,
                    &mut estimate,
                )?
            } else if let Some(fee) = deferred {
                paged::deferred(source, &mut sink, limit, r, fee, policy.strategy)?
            } else if let Some(h) = group {
                paged::grouped(source, &mut sink, limit, r, h)?
            } else {
                paged::grid(source, &mut sink, limit, r, policy, |_, _, _| 1)?
            }
        } else {
            paged::write(source, &mut sink, limit, policy, |_, _, _| 1)?
        };
        sink.flush()?;
        (None, size, clock.elapsed().as_nanos(), 0)
    } else {
        let index = if full {
            let all = source.collect::<io::Result<Vec<_>>>()?;
            Relation::with_policy(&all, policy, |_, _, _| 1)
        } else {
            Relation::streamed(source, &mut scratch, limit, policy, |_, _, _| 1)?
        };
        let build = clock.elapsed().as_nanos();
        let size = index.size();
        let start = Instant::now();
        let mut file = BufWriter::with_capacity(BUFFER, File::create_new(output)?);
        index.write(&mut file)?;
        file.flush()?;
        (Some(index), size, build, start.elapsed().as_nanos())
    };
    let combined = clock.elapsed().as_nanos();
    let disk = scratch.metadata()?.len();
    let mut image = File::open(output)?;
    let length = image.metadata()?.len();
    assert_eq!(count * 24, bytes);
    assert_eq!(
        length,
        size.framing + size.payload + size.navigation + size.replicas
    );
    let mut reference = rows(BufReader::with_capacity(BUFFER, File::open(data)?));
    let start = Instant::now();
    let mut checked = 0u64;
    let mut charge = Traffic::default();
    let mut compare = |row| {
        assert_eq!(row, reference.next().unwrap().unwrap());
        checked += 1;
        true
    };
    let mut head = [0u8; 20];
    let magic = if let Some(index) = &index {
        image.read_exact(&mut head)?;
        charge.parts = u64::from(u32::from_le_bytes(head[8..12].try_into().unwrap()));
        assert_eq!(count, u64::from_le_bytes(head[12..20].try_into().unwrap()));
        index.visit(ORDERS[0], &[], 0, None, &mut charge.local, &mut compare);
        std::str::from_utf8(&head[..8]).unwrap()
    } else {
        let mut file = Archive::open(image, &mut charge)?;
        let q = Query::new(ORDERS[0], &[], 0, None)?;
        let format = if plan.is_some() {
            file.buffered(q, limit, &mut charge, &mut compare)?;
            if screen.is_some() {
                "TLMASK01"
            } else if deferred.is_some() {
                "TLAXIS02"
            } else if group.is_some() {
                "TLAXIS01"
            } else {
                "TLGRID01"
            }
        } else {
            file.visit(q, &mut charge, &mut compare)?;
            "TLPAGE01"
        };
        assert_eq!(charge.directory + charge.images, length);
        format
    };
    assert!(reference.next().is_none());
    assert_eq!(checked, count);
    let verify = start.elapsed().as_nanos();
    let extra = crate::scan_meter::projection(&charge.schedule);
    let Traffic {
        directory,
        images,
        leaves,
        parts,
        local,
        ..
    } = charge;
    let Work {
        read_bytes,
        decoded,
        buffered,
        sorted,
    } = local;
    let crate::contract::Size {
        framing,
        payload,
        navigation,
        replicas,
    } = size;
    let factor = factor.unwrap_or(0);
    if let Some(selection) = screen {
        let paged::Estimate {
            planned,
            candidates,
            occupied,
            projected,
            records,
            active,
            joint,
            redundant,
            stored,
            expected,
            heap,
        } = estimate;
        run += &format!(
            r#","screening":"{selection:?}","mask_planned":{planned},"mask_candidates":{candidates},"mask_deposits":{occupied},"mask_projections":{projected},"mask_records":{records},"mask_active":{active},"mask_joint":{joint},"mask_spare":{redundant},"mask_bits":{stored},"mask_accepts":{expected},"mask_heap":{heap}"#
        );
    }
    println!(
        r#"{{"rows":{count},"checked":{checked},"input_bytes":{bytes},"buffer":{BUFFER},"limit":{limit},"factor":{factor},"mode":"{mode}","turn_price":{turn_price},"prefix_prices":{prefix_prices},"cyclic_only":{cyclic_only}{run},"scratch_bytes":{disk},"image_bytes":{length},"magic":"{magic}","parts":{parts},"build_ns":{build},"write_ns":{write},"build_write_ns":{combined},"verify_ns":{verify},"directory_bytes":{directory},"window_bytes":{images},"windows":{leaves},"framing":{framing},"payload":{payload},"navigation":{navigation},"replicas":{replicas},"read_bytes":{read_bytes},"decoded":{decoded},"buffered":{buffered},"sorted":{sorted}{extra}}}"#
    );
    Ok(())
}

#[test]
fn source_reader_reports_all_partial_rows() {
    let row = [0u8; 48];
    for n in 1..24 {
        let mut input = rows(&row[..24 + n]);
        assert_eq!(input.next().unwrap().unwrap(), [0, 0, 0]);
        assert_eq!(
            input.next().unwrap().unwrap_err().kind(),
            io::ErrorKind::UnexpectedEof
        );
        assert!(input.next().is_none());
    }
}

#[cfg(test)]
mod price_tests {
    use super::*;
    #[test]
    fn parse_only_complete_physical_prices() {
        for s in [
            "@occurrences128",
            "1+2@occurrences128",
            "c1@occurlate128",
            "1+2+3+65536@occurstrict128",
            "4@late128",
            "r1+2+3+4+5@occurstrict128",
            "u1+2+3+4@occurrences128",
            "p1+2+3+4+5+6@occurrences128",
            "r1+2+3+4+65536@occurrences128",
            "1+2+3+4+5@occurrences128",
            "z1+2+3+4+5@occurrences128",
            "y1+2+3+4@occurstrict128",
            "l1+2+3+4@occurstrict128",
            "e1+2+3+4@occurpriced128",
            "b1+2+3+4@occurlate128",
            "x1+2+3+65536@occurlate128",
            "z1+2+3@occurlate128",
        ] {
            assert!(physical(s).is_err());
        }
        assert_eq!(
            physical("c0+1+2+65535@occurstrict256").unwrap(),
            (
                "occurstrict256",
                Strategy::Prefixes {
                    prices: [0, 1, 2, 65535],
                    cyclic_only: true
                }
            )
        );
        assert_eq!(
            physical("r1+2+3+4+5@occurrences128").unwrap(),
            (
                "occurrences128",
                Strategy::Coalesced {
                    prices: [1, 2, 3, 4],
                    fee: 5,
                    mode: Coalescing::Joint
                }
            )
        );
        for (tag, policy, arm) in [
            ("z", Compression::MinBytes, "occurstrict128"),
            ("x", Compression::MaxRepeats, "occurlate128"),
            ("y", Compression::KeepOwner, "occurrences128"),
            ("l", Compression::PrivateLabels, "occurrences128"),
            ("e", Compression::PrivateEvents, "occurrences128"),
            ("b", Compression::PrivateBoth, "occurrences128"),
        ] {
            assert_eq!(
                physical(&format!("{tag}1+2+3+4@{arm}")).unwrap(),
                (
                    arm,
                    Strategy::Minimum {
                        prices: [1, 2, 3, 4],
                        policy
                    }
                )
            );
        }
        assert_eq!(
            physical("256@occurrences128").unwrap(),
            ("occurrences128", Strategy::Turned(256))
        );
    }
}
