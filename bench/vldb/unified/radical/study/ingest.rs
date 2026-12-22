//! One measured construction or separate readback. The caller provides
//! fresh output and scratch paths. Existing files are never overwritten.
#[path = "../../contract.rs"]
pub mod contract;
#[path = "../mod.rs"]
pub mod radical;

use contract::{Index, Triple, Work, ORDERS};
use radical::{CycleCheck, Relation, Routing, ScanMethod, Shape, Validation};
use std::fs::{File, OpenOptions};
use std::io::{self, BufRead, BufReader, BufWriter, Read, Write};
use std::time::Instant;

#[derive(Clone, Copy)]
enum Pattern {
    Same,
    Clusters,
    Shift,
    Stripe,
    Unique,
    Wide,
}

impl Pattern {
    fn parse(s: &str) -> io::Result<Self> {
        match s {
            "identical" => Ok(Self::Same),
            "cluster" => Ok(Self::Clusters),
            "shift" => Ok(Self::Shift),
            "stripe" => Ok(Self::Stripe),
            "unique" => Ok(Self::Unique),
            "wide" => Ok(Self::Wide),
            _ => Err(io::Error::other("unknown generator")),
        }
    }
    fn object(self, s: u64, j: u64, m: u64) -> u64 {
        match self {
            Self::Same => j,
            Self::Shift => 16 * ((s + j) / 17) + j,
            Self::Clusters if j < 14 => 16 * (s / 250) + j,
            Self::Stripe if j < 14 => 16 * (s % m.div_ceil(250)) + j,
            Self::Clusters | Self::Stripe => 16 * (s + m) + j,
            Self::Unique | Self::Wide => {
                let base = ((16 * s + j) * 1_000_003 + 97) % (1 << 24);
                if matches!(self, Self::Wide) {
                    base | ((j & 1) << 63)
                } else {
                    base
                }
            }
        }
    }
    fn star(self, s: u64, m: u64) -> [Triple; 16] {
        let mut star = std::array::from_fn(|j| {
            let j = j as u64;
            [s, 1 + j / 4, self.object(s, j, m)]
        });
        star.sort_unstable();
        star
    }
    fn contains(self, [s, p, o]: Triple, m: u64) -> bool {
        s < m && (1..=4).contains(&p) && (4 * p - 4..4 * p).any(|j| self.object(s, j, m) == o)
    }
}

fn number(s: &str) -> io::Result<u64> {
    let n = s.parse::<u64>().map_err(io::Error::other)?;
    if n == 0 || n > 1 << 24 || n % 16 != 0 {
        return Err(io::Error::other(
            "use a positive multiple of 16 through 2^24",
        ));
    }
    Ok(n)
}

fn input(kind: &str, source: &str) -> io::Result<Box<dyn Iterator<Item = io::Result<Triple>>>> {
    if kind == "file" {
        let source: Box<dyn Read> = if source == "-" {
            Box::new(io::stdin().lock())
        } else {
            Box::new(File::open(source)?)
        };
        let mut input = BufReader::with_capacity(24 * 4096, source);
        Ok(Box::new(std::iter::from_fn(move || {
            match input.fill_buf() {
                Err(e) => return Some(Err(e)),
                Ok([]) => return None,
                Ok(_) => {}
            }
            let mut bytes = [0u8; 24];
            Some(input.read_exact(&mut bytes).map(|()| {
                std::array::from_fn(|i| {
                    u64::from_le_bytes(bytes[8 * i..8 * (i + 1)].try_into().unwrap())
                })
            }))
        })))
    } else {
        let graph = Pattern::parse(kind)?;
        let m = number(source)? / 16;
        Ok(Box::new((0..m).flat_map(move |s| graph.star(s, m)).map(Ok)))
    }
}

fn verify(kind: &str, source: &str, path: &str) -> io::Result<()> {
    let db = Relation::open(&std::fs::read(path)?)?;
    let mut w = Work::default();
    if kind == "file" {
        let mut rows = input(kind, source)?.collect::<io::Result<Vec<_>>>()?;
        assert!(rows.is_sorted());
        rows.dedup();
        for order in ORDERS {
            rows.sort_unstable_by_key(|row| order.map(|i| row[i]));
            let mut seq = rows.iter();
            db.visit(order, &[], 0, None, &mut w, &mut |row| {
                assert_eq!(seq.next(), Some(&row));
                true
            });
            assert!(seq.next().is_none());
        }
        assert_eq!(w.decoded, 6 * rows.len() as u64);
    } else {
        let graph = Pattern::parse(kind)?;
        let n = number(source)?;
        for order in ORDERS {
            let mut prior = None;
            let before = w.decoded;
            db.visit(order, &[], 0, None, &mut w, &mut |row| {
                let key = order.map(|i| row[i]);
                assert!(prior.is_none_or(|last| last < key));
                assert!(graph.contains(row, n / 16));
                prior = Some(key);
                true
            });
            assert_eq!(w.decoded - before, n);
        }
    }
    println!("verified=6 distinct={}", w.decoded / 6);
    Ok(())
}

/// Explicit, separately charged fixture preparation. Existing POS sources
/// skip this stage. The converter itself has no access to this allocation.
fn prepare(kind: &str, source: &str, path: &str) -> io::Result<()> {
    let mut rows = input(kind, source)?.collect::<io::Result<Vec<_>>>()?;
    assert!(rows.is_sorted());
    for row in &mut rows {
        row.rotate_left(1);
    }
    rows.sort_unstable();
    let mut file = BufWriter::new(File::create_new(path)?);
    for id in rows.iter().flatten() {
        file.write_all(&id.to_le_bytes())?;
    }
    file.flush()?;
    file.get_ref().sync_data()?;
    println!(
        "sorted_rows={} ordered_bytes={}",
        rows.len(),
        file.get_ref().metadata()?.len()
    );
    Ok(())
}

/// Compare the reconstructed graph to an independent canonical stream
/// without retaining all source rows or relying on a hash collision bound.
fn verify_spo(db: Relation, kind: &str, source: &str, mode: &str, budget: usize) -> io::Result<()> {
    let mut last = None;
    let mut rows = input(kind, source)?.filter(|item| {
        let Ok(row) = item else {
            return true;
        };
        if last == Some(*row) {
            return false;
        }
        last = Some(*row);
        true
    });
    let mut verdict = Ok(());
    let mut first = None;
    let mut compare = |row| {
        first.get_or_insert(row);
        verdict = match rows.next() {
            Some(Err(e)) => Err(e),
            Some(Ok(expected)) if expected == row => Ok(()),
            _ => Err(io::Error::other("SPO disagreement")),
        };
        verdict.is_ok()
    };
    let mut scan = |w: &mut Work| {
        let method = match mode {
            "blocks-spo" => ScanMethod::Blocks,
            "scatter-spo" => ScanMethod::Scatter,
            "smaller-spo" => ScanMethod::Smaller,
            _ => {
                db.visit(ORDERS[0], &[], 0, None, w, &mut compare);
                return Ok(None);
            }
        };
        db.try_scan_spo(method, budget, w, &mut compare)
            .map(Some)
            .ok_or_else(|| io::Error::other("SPO sweep declined"))
    };
    let mut w = Work::default();
    #[cfg(feature = "footprint")]
    let stats = if mode == "verify-spo" {
        scan(&mut w)?
    } else {
        let (value, work, observed) = db.cache_model(scan);
        w = work;
        for (name, lines) in ["image", "slots", "heads", "links"]
            .into_iter()
            .zip(observed)
        {
            println!(
                "{name}_refs={} {name}_lines={} {name}_32k={} {name}_2m={}",
                lines.references, lines.sequential_lines, lines.misses_32k, lines.misses_2m
            );
        }
        value?
    };
    #[cfg(not(feature = "footprint"))]
    let stats = scan(&mut w)?;
    if let Some(stats) = stats {
        println!("blocks={} preflight={} reserved={} bound={} peak={} placed={} scheduled={} end_reloads={} slot_reloads={} first_bytes={} complete={}",
        usize::from(stats.blocks), stats.preflight_bytes, stats.reserved_bytes,stats.carry_bound,stats.max_live,
        stats.placed,stats.scheduled,stats.end_reloads,stats.slot_reloads,stats.first_read_bytes.unwrap_or(0),usize::from(stats.complete));
    } else if mode == "cycle-spo" {
        let mut initial = Work::default();
        assert_eq!(db.seek(ORDERS[0], &[], 0, &mut initial), first);
        println!(
            "first_bytes={} first_buffered={} first_sorted={}",
            initial.read_bytes, initial.buffered, initial.sorted
        );
    }
    if mode != "verify-spo" {
        println!("buffered={} sorted={}", w.buffered, w.sorted);
    }
    verdict?;
    if rows.next().transpose()?.is_some() {
        return Err(io::Error::other("trailing SPO records"));
    }
    println!(
        "verified=1 distinct={} read_bytes={}",
        w.decoded, w.read_bytes
    );
    Ok(())
}

fn checked(mode: &str, path: &str) -> io::Result<Relation> {
    let (source, policy) = mode
        .split_once('-')
        .ok_or_else(|| io::Error::other("unknown validation mode"))?;
    let method = match policy {
        "original" => Validation::Original,
        "heads" => Validation::Heads,
        "ready" => Validation::Ready,
        "smaller" => Validation::Smaller,
        _ => return Err(io::Error::other("unknown validation mode")),
    };
    let wall = Instant::now();
    let ((db, receipt), input_bytes, window, open_ns) = match source {
        "open" => {
            let image = std::fs::read(path)?;
            let len = image.len() as u64;
            let start = Instant::now();
            (
                Relation::open_checked(&image, method)?,
                len,
                len,
                start.elapsed().as_nanos(),
            )
        }
        "stream" | "walk" => {
            let check = if source == "walk" {
                CycleCheck::Walk
            } else {
                CycleCheck::Rebuild
            };
            let file = File::open(path)?;
            let len = file.metadata()?.len();
            let window = 64 << 10;
            let mut input = BufReader::with_capacity(window, file);
            (
                Relation::open_reader_with(&mut input, len, method, check)?,
                len,
                window as u64,
                wall.elapsed().as_nanos(),
            )
        }
        _ => return Err(io::Error::other("unknown validation source")),
    };
    let file_ns = wall.elapsed().as_nanos();
    println!("input_bytes={input_bytes} window={window} file_ns={file_ns}");
    if let Some(audit) = receipt.samples {
        println!(
            "walk={} samples={} sample_bytes={} cycle_workspace={}",
            usize::from(audit.method == CycleCheck::Walk),
            audit.count,
            audit.packed_bytes,
            audit.workspace
        );
    }
    let [heads, labels, tokens] = db.incidence_dimensions();
    let n = db.count(ORDERS[0], &[], &mut Work::default());
    let choice = match receipt.method {
        Validation::Original => 0,
        Validation::Heads => 1,
        Validation::Ready => 2,
        Validation::Smaller => unreachable!(),
    };
    println!("choice={choice} heads={heads} labels={labels} tokens={tokens} rows={n} open_ns={open_ns} workspace={} probes={} incidence_bytes={}",receipt.workspace,receipt.owner_checks,receipt.incidence_bytes);
    #[cfg(feature = "footprint")]
    println!(
        "decode_bytes={} check_bytes={}",
        receipt.decode_bytes, receipt.check_bytes
    );
    Ok(db)
}

fn wire(args: &[String], predicates: radical::PredicateMode) -> io::Result<()> {
    use radical::stream::WirePlan;
    let count = |text: &String| text.parse::<usize>().map_err(io::Error::other);
    let usage = || {
        io::Error::other(concat!(
        "wire-plan CAP N S P | census-plan CAP SPO_TXT POS_TXT | ",
        "pair-wire|native-wire file SPO CAP POS IMAGE N S P VECTOR_BYTES DISK_BYTES | ",
        "pair-bounded|native-bounded file SPO CAP POS IMAGE SPO_TXT POS_TXT VECTOR_BYTES DISK_BYTES"
    ))
    };
    let [mode, rest @ ..] = args else {
        return Err(usage());
    };
    let (block, dimensions, streams) = if mode.ends_with("-plan") {
        let [cap, dims @ ..] = rest else {
            return Err(usage());
        };
        (cap, dims, None)
    } else {
        let [kind, source, cap, pos, image, dims @ .., memory, disk] = rest else {
            return Err(usage());
        };
        if kind != "file" {
            return Err(usage());
        }
        (cap, dims, Some((source, pos, image, memory, disk)))
    };
    let cap = count(block)?;
    let measured = mode == "census-plan" || mode.ends_with("-bounded");
    let plan = match (measured, dimensions) {
        (true, [a, b]) => WirePlan::from_census(cap, File::open(a)?, File::open(b)?)?,
        (false, [n, s, p]) => WirePlan::new(count(n)?, count(s)?, count(p)?, cap)?,
        _ => return Err(usage()),
    };
    let plan = plan.with_predicates(predicates);
    let [vectors, bytes] = plan.required();
    println!("vector_ceiling={vectors} image_ceiling={bytes}");
    let Some((source, pos, image, memory, disk)) = streams else {
        return Ok(());
    };
    let available = [count(memory)? as u64, count(disk)? as u64];
    if available[0] < vectors || available[1] < bytes {
        return Err(io::Error::other("insufficient native migration budget"));
    }
    if source == "-" && pos == "-" {
        return Err(io::Error::other("two streams need separate inputs"));
    }
    let spo = input("file", source)?;
    let native = mode.starts_with("native-");
    let labels = input("file", pos)?.map(|item| {
        item.map(|mut row| {
            if native {
                row.rotate_right(1);
            }
            row
        })
    });
    let mut file = OpenOptions::new()
        .read(true)
        .write(true)
        .create_new(true)
        .open(image)?;
    let result = Relation::migrate_wire(spo, labels, &mut file, plan, available)?;
    file.sync_data()?;
    if predicates != radical::PredicateMode::Flat {
        println!("predicate_mode={:?}", result.predicate_mode);
    }
    let w = result.build;
    let c = &w.counts;
    if measured {
        println!(
            "receipt_match=1 span={} s_range={} enforced_bytes={bytes}",
            w.longest_span, w.subject_range
        );
    }
    println!("source={} pos_source={} rows={} subjects={} heads={} labels={} predicates={} tokens={} giants={}",c.source,w.pos_source,c.distinct,c.subjects,c.heads,c.labels,c.predicates,c.tokens,c.giant_stars);
    println!(
        "bytes={} moved={} object_reads={} refills={} lookup_bytes={} label_mask_bytes={}",
        result.bytes,
        result.moved,
        result.object_reads,
        result.refills,
        w.lookup_bytes,
        w.label_mask_bytes
    );
    Ok(())
}

fn main() -> io::Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    let mut predicates = radical::PredicateMode::Flat;
    let commands = match args.as_slice() {
        [command, label, rest @ ..] if command == "catalog" => {
            predicates = match label.as_str() {
                "flat" => radical::PredicateMode::Flat,
                "cuts" => radical::PredicateMode::Cuts,
                "sampled" => radical::PredicateMode::Sampled,
                "guarded" => radical::PredicateMode::Guarded,
                _ => {
                    return Err(io::Error::other(
                        "catalog flat|cuts|sampled|guarded plus a wire or bounded operation",
                    ))
                }
            };
            rest
        }
        _ => args.as_slice(),
    };
    if commands.first().is_some_and(|m| {
        matches!(
            m.as_str(),
            "wire-plan"
                | "pair-wire"
                | "native-wire"
                | "census-plan"
                | "pair-bounded"
                | "native-bounded"
        )
    }) {
        return wire(commands, predicates);
    }
    if let [mode, path] = args.as_slice() {
        return checked(mode, path).map(drop);
    }
    if let [mode, source, image, rest @ ..] = args.as_slice() {
        if let Some((phase, route)) = mode
            .split_once('-')
            .filter(|(phase, _)| matches!(*phase, "ready" | "stream" | "walk"))
        {
            let open = match phase {
                "walk" => "walk-ready",
                "stream" => "stream-ready",
                _ => "open-ready",
            };
            let budget = match (route, rest) {
                ("verify-spo", []) => 0,
                ("blocks-spo" | "scatter-spo" | "smaller-spo", []) => 256 << 20,
                ("blocks-spo" | "scatter-spo" | "smaller-spo", [bytes]) => {
                    bytes.parse().map_err(io::Error::other)?
                }
                _ => {
                    return Err(io::Error::other(
                        "open and verify SPO IMAGE with optional SCAN_BYTES only for sweeps",
                    ))
                }
            };
            return verify_spo(checked(open, image)?, "file", source, route, budget);
        }
    }
    let [mode, kind, source, block, scratch, output, options @ ..] = args.as_slice() else {
        return Err(io::Error::other(
            "carry|grid|journal|pages|cut|whole|pair|native|pair-counted|native-counted|prepare|verify|verify-spo|cycle-spo|blocks-spo|scatter-spo|smaller-spo GRAPH|file N|SPO.bin BLOCK SPILL|POS.bin IMAGE [LABELS]",
        ));
    };
    let label_limit = match (mode.as_str(), options) {
        ("journal" | "pair-counted" | "native-counted", [limit]) => {
            limit.parse::<usize>().map_err(io::Error::other)?
        }
        ("pair-counted" | "native-counted", _) => {
            return Err(io::Error::other(
                "counted migration requires the exact distinct POS label count",
            ))
        }
        ("journal", _) => {
            return Err(io::Error::other(
                "journal requires the maximum distinct label count",
            ))
        }
        (_, []) => 0,
        _ => return Err(io::Error::other("unexpected extra arguments")),
    };
    match mode.as_str() {
        "verify" => return verify(kind, source, output),
        "verify-spo" | "cycle-spo" | "blocks-spo" | "scatter-spo" | "smaller-spo" => {
            return verify_spo(
                Relation::open(&std::fs::read(output)?)?,
                kind,
                source,
                mode,
                256 << 20,
            )
        }
        "prepare" => return prepare(kind, source, output),
        _ => {}
    }
    let block = block.parse::<usize>().map_err(io::Error::other)?;
    let begin = Instant::now();
    let rows = input(kind, source)?;
    let (db, work) = match mode.as_str() {
        "native" | "pair" | "native-counted" | "pair-counted" => {
            if source == "-" && scratch == "-" {
                return Err(io::Error::other("two streams need separate inputs"));
            }
            let pos = input("file", scratch)?.map(|item| {
                item.map(|mut row| {
                    if matches!(mode.as_str(), "native" | "native-counted") {
                        row.rotate_right(1);
                    }
                    row
                })
            });
            let (db, w) = if matches!(mode.as_str(), "pair-counted" | "native-counted") {
                let result = Relation::migrate_counted(rows, pos, block, label_limit)?;
                println!("expected_labels={label_limit}");
                result
            } else {
                Relation::migrate(rows, pos, block)?
            };
            println!("pos_source={} rank_bytes={} lookup_bytes={} label_mask_bytes={} largest_star={} largest_bucket={}",w.pos_source,w.rank_bytes,w.lookup_bytes,w.label_mask_bytes,w.largest_star,w.largest_bucket);
            (db, Some(w.counts))
        }
        "whole" => {
            let rows = rows.collect::<io::Result<Vec<_>>>()?;
            (Relation::routed(&rows, Shape::Runs, Routing::Reverse), None)
        }
        "cut" | "carry" | "grid" | "journal" | "pages" => {
            let mut file = OpenOptions::new()
                .create_new(true)
                .read(true)
                .write(true)
                .open(scratch)?;
            let (db, w) = if mode == "pages" {
                let (db, w) = Relation::paged(rows, &mut file, block)?;
                println!("pages={} windows={} decoded={} refills={} sections={} mixed={} blocks={} indirect={} shifts={}", w.pages,w.windows,w.decoded,w.refills,w.sections,w.mixed,w.blocks,w.indirect,w.shifts);
                println!("label_mask_bytes={}", w.label_mask_bytes);
                #[cfg(feature = "footprint")]
                for (name, data) in ["block", "shift"].into_iter().zip(w.lookups) {
                    println!(
                        "{name}_words={} {name}_lines={} {name}_32k={} {name}_2m={}",
                        data.references, data.sequential_lines, data.misses_32k, data.misses_2m
                    );
                }
                (db, w.counts)
            } else if mode == "journal" {
                Relation::journaled(rows, &mut file, block, label_limit)?
            } else if mode == "grid" {
                Relation::streamed_grid(rows, &mut file, block, true)?
            } else {
                Relation::streamed(rows, &mut file, block, mode == "carry")?
            };
            assert_eq!(w.spill_bytes, file.metadata()?.len());
            (db, Some(w))
        }
        _ => return Err(io::Error::other("unknown mode")),
    };
    let build_ns = begin.elapsed().as_nanos();
    let writing = Instant::now();
    let mut writer = BufWriter::new(File::create_new(output)?);
    db.write(&mut writer)?;
    writer.flush()?;
    writer.get_ref().sync_data()?;
    let write_ns = writing.elapsed().as_nanos();
    let size = db.size();
    let bytes = writer.get_ref().metadata()?.len();
    assert_eq!(
        size.payload + size.navigation + size.replicas + size.framing,
        bytes
    );
    let n = db.count(ORDERS[0], &[], &mut Work::default());
    println!("rows={n} bytes={bytes} payload={} navigation={} replicas={} framing={} build_ns={build_ns} write_ns={write_ns}",size.payload,size.navigation,size.replicas,size.framing);
    if let Some(w) = work {
        assert_eq!(w.distinct, n);
        #[cfg(feature = "footprint")]
        if mode == "journal" {
            for (name, data) in ["cursor", "slot"].into_iter().zip(w.replay) {
                println!(
                    "{name}_words={} {name}_lines={} {name}_32k={} {name}_2m={}",
                    data.references, data.sequential_lines, data.misses_32k, data.misses_2m
                );
            }
        }
        println!("source={} subjects={} batches={} giants={} tokens={} extensions={} patches={} heads={} labels={} predicates={} runs={} spill={}",w.source,w.subjects,w.batches,w.giant_stars,w.tokens,w.extensions,w.patched_slots,w.heads,w.labels,w.predicates,w.sorted_runs,w.spill_bytes);
    }
    Ok(())
}
