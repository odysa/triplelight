//! Standalone sizing pass for the stitched maximal-run builder.
//! Input is headerless LE u64 triples. Use "-" for a pipe.
use std::fs::File;
use std::io::{self, BufRead, BufReader, Read};

type Key = [u64; 3];
type Label = [u64; 2];

fn rows(mut input: impl BufRead, order: [usize; 3], mut visit: impl FnMut(Key)) -> io::Result<u64> {
    let mut previous = None;
    let mut source = 0;
    while !input.fill_buf()?.is_empty() {
        let mut bytes = [0; 24];
        input.read_exact(&mut bytes)?;
        let key = order.map(|i| u64::from_le_bytes(bytes[i * 8..(i + 1) * 8].try_into().unwrap()));
        source += 1;
        if previous.is_some_and(|last| last > key) {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                format!("decreasing key in record {source}"),
            ));
        }
        if previous != Some(key) {
            previous = Some(key);
            visit(key);
        }
    }
    Ok(source)
}

#[derive(Default)]
struct Labels {
    distinct: u64,
    predicates: u64,
    labels: u64,
    previous: Option<Label>,
    degree: u64,
    largest: u64,
}
impl Labels {
    fn count(&mut self, [p, o, _]: Key) {
        self.distinct += 1;
        if self.previous != Some([p, o]) {
            self.predicates += u64::from(self.previous.is_none_or(|key| key[0] != p));
            self.labels += 1;
            self.degree = 0;
            self.previous = Some([p, o]);
        }
        self.degree += 1;
        self.largest = self.largest.max(self.degree);
    }
}

#[derive(Default)]
struct Counts {
    ranges: Key,
    rows: u64,
    subjects: u64,
    largest: u64,
    giants: u64,
    giant_rows: u64,
    batches: u64,
    tokens: u64,
    heads: u64,
    provisional: u64,
    extensions: u64,
    patches: u64,
    span: u64,
}

struct Run {
    key: Label,
    first: u64,
    crossed: bool,
}

#[derive(Default)]
struct Front {
    active: Vec<Run>,
    next: Vec<Run>,
    endings: Vec<u64>,
    original: Vec<u64>,
}
fn groups(starts: &mut Vec<u64>) -> u64 {
    starts.sort_unstable();
    starts.dedup();
    let n = starts.len() as u64;
    starts.clear();
    n
}

impl Front {
    // At a batch cut all unextended old slots expire provisionally.
    // An equal label still continues in the final grammar.
    fn change(&mut self, star: &[Label], cut: bool, counts: &mut Counts) {
        let mut fresh = star.iter().copied().peekable();
        let rank = counts.subjects;
        for old in self.active.drain(..) {
            while fresh.peek().is_some_and(|k| *k < old.key) {
                self.next.push(Run {
                    key: fresh.next().unwrap(),
                    first: rank,
                    crossed: false,
                });
                counts.tokens += 1;
            }
            let carry = fresh.peek() == Some(&old.key);
            if !old.crossed && (cut || !carry) {
                self.original.push(old.first);
            }
            if carry {
                fresh.next();
                if cut {
                    counts.extensions += 1;
                    counts.patches += u64::from(!old.crossed);
                }
                self.next.push(Run {
                    crossed: cut || old.crossed,
                    ..old
                });
            } else {
                self.endings.push(old.first);
                counts.span = counts.span.max(rank - old.first);
            }
        }
        for key in fresh {
            self.next.push(Run {
                key,
                first: rank,
                crossed: false,
            });
            counts.tokens += 1;
        }
        counts.heads += groups(&mut self.endings);
        counts.provisional += groups(&mut self.original);
        std::mem::swap(&mut self.active, &mut self.next);
    }
}

// A giant never joins a neighboring interval. Keep its degree, release
// its partial label buffer and skip additional labels until the next ID.
struct Survey {
    cap: usize,
    used: usize,
    last: Option<u64>,
    degree: u64,
    star: Vec<Label>,
    front: Front,
    counts: Counts,
    low: Key,
    high: Key,
}
impl Survey {
    fn new(cap: usize) -> Self {
        Self {
            cap,
            used: 0,
            last: None,
            degree: 0,
            star: Vec::new(),
            front: Front::default(),
            counts: Counts::default(),
            low: [u64::MAX; 3],
            high: [0; 3],
        }
    }
    fn close(&mut self) {
        if self.degree == 0 {
            return;
        }
        if self.degree > self.cap as u64 {
            self.front.change(&[], false, &mut self.counts);
            let c = &mut self.counts;
            c.giants += 1;
            c.giant_rows += self.degree;
            c.heads += 1;
            c.provisional += 1;
            c.tokens += self.degree;
            c.span = c.span.max(1);
            self.used = 0;
        } else {
            let cut = self.used + self.star.len() > self.cap;
            if cut || self.used == 0 {
                self.counts.batches += 1;
                self.used = 0;
            }
            self.front.change(&self.star, cut, &mut self.counts);
            self.used += self.star.len();
        }
        let c = &mut self.counts;
        c.subjects += 1;
        c.largest = c.largest.max(self.degree);
        c.rows += self.degree;
        self.star.clear();
        self.degree = 0;
    }
    fn count(&mut self, key: Key) {
        let [s, p, o] = key;
        if self.last != Some(s) {
            self.close();
            self.last = Some(s);
        }
        for (i, id) in key.into_iter().enumerate() {
            self.low[i] = self.low[i].min(id);
            self.high[i] = self.high[i].max(id);
        }
        self.degree += 1;
        if self.degree <= self.cap as u64 {
            self.star.push([p, o]);
        }
    }
    fn end(mut self) -> Counts {
        self.close();
        self.front.change(&[], false, &mut self.counts);
        self.counts.ranges = std::array::from_fn(|i| self.high[i].saturating_sub(self.low[i]));
        self.counts
    }
}

fn main() -> io::Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    let [mode, path, rest @ ..] = args.as_slice() else {
        return Err(io::Error::other("census spo|pos|pos-spo FILE|- [CAP]"));
    };
    let reader: Box<dyn Read> = if path == "-" {
        Box::new(io::stdin().lock())
    } else {
        Box::new(File::open(path)?)
    };
    let stream = BufReader::with_capacity(1 << 20, reader);
    match mode.as_str() {
        "spo" => {
            let cap: usize = match rest {
                [] => 65_536,
                [n] => n.parse().map_err(io::Error::other)?,
                _ => return Err(io::Error::other("one optional block size")),
            };
            if !(1..=1 << 20).contains(&cap) {
                return Err(io::Error::other("cap outside 1..=1048576"));
            }
            let mut survey = Survey::new(cap);
            let source = rows(stream, [0, 1, 2], |r| survey.count(r))?;
            let c = survey.end();
            let [s, p, o] = c.ranges;
            println!("source={source} rows={} cap={cap} subjects={} max_degree={} batches={} giants={} giant_rows={} tokens={} heads={} provisional={} extensions={} patches={} span={} spill={} s_range={s} p_range={p} o_range={o}", c.rows,c.subjects,c.largest,c.batches,c.giants,c.giant_rows,c.tokens,c.heads,c.provisional,c.extensions,c.patches,c.span,24u128*c.tokens as u128);
        }
        "pos" | "pos-spo" if rest.is_empty() => {
            let order = if mode == "pos" { [0, 1, 2] } else { [1, 2, 0] };
            let mut labels = Labels::default();
            let source = rows(stream, order, |r| labels.count(r))?;
            println!(
                "source={source} rows={} predicates={} labels={} max_posting={}",
                labels.distinct, labels.predicates, labels.labels, labels.largest
            );
        }
        _ => {
            return Err(io::Error::other(
                "census spo FILE|- [CAP] or census pos|pos-spo FILE|-",
            ))
        }
    }
    Ok(())
}

#[cfg(test)]
#[path = "../../../contract.rs"]
pub mod contract;
#[cfg(test)]
#[path = "../../mod.rs"]
pub mod radical;
#[cfg(test)]
mod tests {
    use super::*;
    use crate::radical::Relation;
    use std::io::Cursor;

    #[test]
    fn canonical_and_physical_pos_with_short_reads() {
        let raw = [
            [u64::MAX, 0, 1],
            [3, 2, 0],
            [3, 2, 0],
            [4, 2, 0],
            [0, 2, u64::MAX],
        ];
        for order in [[0, 1, 2], [1, 2, 0]] {
            let data = raw
                .into_iter()
                .flat_map(|[s, p, o]| if order[0] == 0 { [p, o, s] } else { [s, p, o] })
                .flat_map(u64::to_le_bytes)
                .collect::<Vec<_>>();
            let mut ls = Labels::default();
            assert_eq!(
                rows(
                    BufReader::with_capacity(7, Cursor::new(&data)),
                    order,
                    |r| ls.count(r)
                )
                .unwrap(),
                5
            );
            assert_eq!(
                (ls.distinct, ls.predicates, ls.labels, ls.largest),
                (4, 2, 3, 2)
            );
            assert!(rows(Cursor::new(&data[0..data.len() - 1]), order, |_| {}).is_err());
            assert!(rows(
                Cursor::new(data.into_iter().rev().collect::<Vec<_>>()),
                order,
                |_| {}
            )
            .is_err());
        }
    }

    #[test]
    fn census_agrees_with_build_across_every_three_star_pattern_and_seam() {
        let path = std::env::temp_dir().join(format!("grammar-census-{}", std::process::id()));
        let mut spill = std::fs::OpenOptions::new()
            .read(true)
            .write(true)
            .create_new(true)
            .open(&path)
            .unwrap();
        std::fs::remove_file(path).unwrap();
        for mask in 0..512 {
            let mut triples = Vec::new();
            for bit in 0..9 {
                if mask & (1 << bit) != 0 {
                    triples.push([u64::MAX - 2 + bit / 3, 0, bit % 3]);
                }
            }
            for cap in 1..=5 {
                let mut survey = Survey::new(cap);
                for &row in &triples {
                    survey.count(row);
                }
                let c = survey.end();
                spill.set_len(0).unwrap();
                let (_, built) =
                    Relation::streamed(triples.iter().copied().map(Ok), &mut spill, cap, true)
                        .unwrap();
                assert_eq!(
                    [
                        c.rows,
                        c.subjects,
                        c.batches,
                        c.giants,
                        c.tokens,
                        c.heads,
                        c.extensions,
                        c.patches
                    ],
                    [
                        built.distinct,
                        built.subjects as u64,
                        built.batches as u64,
                        built.giant_stars as u64,
                        built.tokens as u64,
                        built.heads as u64,
                        built.extensions as u64,
                        built.patched_slots as u64
                    ],
                    "{mask}/{cap}"
                );
                assert!(c.provisional <= c.heads && c.heads <= c.provisional + c.patches);
            }
        }
    }
}
