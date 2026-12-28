//! Balanced positive-length reachability on trusted, sorted graph inputs.
mod balanced;
mod corpus;
mod edge;
#[allow(dead_code)]
mod format;
mod image;
mod join;
mod mirror;
mod order;
mod role;
mod solve;
mod stripe;

use format::{Table, project::Bridge};
use order::Job;
use solve::{MODES, POLICIES, ResultSet};
use std::fs::File;
use std::io::{BufReader, BufWriter, Read, Write};
use std::path::Path;
use std::time::Instant;

// One process-wide set of reader options. Lift applies to the wavelet only.
static READER: std::sync::OnceLock<u8> = std::sync::OnceLock::new();
const LAYOUT: [&str; 3] = ["J", "M", "N"];
const FLAGS: [u64; 3] = [257, 258, 262];
const HEADER: [u8; 8] = *b"BRIDGE01";

struct Sample {
    id: u64,
    name: String,
    images: [Vec<u64>; 3],
    q: Vec<Vec<(u64, u64)>>,
}
impl Sample {
    fn eligible(&self) -> bool {
        self.q.len() == 8
    }
    fn views(&self) -> [Table<'_>; 3] {
        self.images.each_ref().map(|b| Table::open(b))
    }
}
fn inputs(index: &Path, sample: &Path) -> Vec<Sample> {
    let mut stores = LAYOUT.map(|a| image::Store::read(&index.join(format!("{a}.idx"))));
    let mut out = vec![];
    for c in corpus::sample(sample) {
        let images = std::array::from_fn(|a| {
            let data = stores[a].group(c.id);
            assert_eq!(data[1], FLAGS[a]);
            data
        });
        let mut q = Vec::new();
        for policy in POLICIES {
            for flip in [false, true] {
                if let Some(test) = balanced::panel(&c.raw, policy, flip) {
                    assert_eq!(test.len(), 20);
                    q.push(test);
                }
            }
        }
        assert_eq!(q[0], c.wants);
        assert_eq!(q[0], balanced::demand(&c.raw));
        assert!(matches!(q.len(), 4 | 8));
        out.push(Sample {
            id: c.id,
            name: c.name,
            q,
            images,
        });
    }
    for store in stores {
        store.close();
    }
    out
}

fn writer(path: &Path) -> BufWriter<File> {
    BufWriter::new(File::create_new(path).unwrap())
}
fn write_word(w: &mut impl Write, x: usize) {
    w.write_all(&(x as u64).to_le_bytes()).unwrap();
}
fn word(r: &mut impl Read) -> usize {
    let mut buf = [0; 8];
    r.read_exact(&mut buf).unwrap();
    usize::try_from(u64::from_le_bytes(buf)).unwrap()
}
fn freeze(data: &[Sample], out: &Path) {
    let mut roster = writer(&out.join("roster.tsv"));
    let mut stats = writer(&out.join("sizes.tsv"));
    let mut f = writer(&out.join("bridge.idx"));
    writeln!(roster, "case\tpredicate\tpolicy\tview\tpos\tx\ty").unwrap();
    writeln!(stats, "case\tn\tsize\tmaps\trows").unwrap();
    let mut lists = Vec::new();
    let mut offset = 16 + 16 * data.len();
    f.write_all(&HEADER).unwrap();
    write_word(&mut f, data.len());
    for c in data {
        for (j, q) in c.q.iter().enumerate() {
            for (p, (x, y)) in q.iter().enumerate() {
                writeln!(
                    roster,
                    "{}\t{}\t{}\t{}\t{p}\t{x}\t{y}",
                    c.name,
                    c.id,
                    POLICIES[j / 2],
                    ["G", "T"][j % 2]
                )
                .unwrap();
            }
        }
        let views = c.views();
        let b = Bridge::build(&views[0]);
        assert_eq!(b.len() != 0, c.eligible());
        let mut raw = vec![];
        b.write(&mut raw);
        for g in &views[1..] {
            let mut bytes = vec![];
            Bridge::build(g).write(&mut bytes);
            assert_eq!(raw, bytes);
        }
        write_word(&mut f, c.id as usize);
        write_word(&mut f, offset);
        offset += raw.len();
        let x = &c.images[0];
        writeln!(
            stats,
            "{}\t{}\t{}\t{}\t{}",
            c.name,
            b.len(),
            raw.len(),
            8 * (x[4] + x[5]),
            x[3]
        )
        .unwrap();
        lists.push(raw);
    }

    for row in lists {
        f.write_all(&row).unwrap();
    }
    roster.flush().unwrap();
    stats.flush().unwrap();
    f.flush().unwrap();
    f.get_ref().sync_all().unwrap();
    assert_eq!(offset as u64, f.get_ref().metadata().unwrap().len());
}
fn reopen(data: &[Sample], path: &Path) -> Vec<Bridge> {
    let mut f = BufReader::new(File::open(path.join("bridge.idx")).unwrap());
    let mut h = [0; 8];
    f.read_exact(&mut h).unwrap();
    assert_eq!(h, HEADER);
    assert_eq!(word(&mut f), data.len());
    let mut starts = Vec::with_capacity(data.len() + 1);
    for c in data {
        assert_eq!(word(&mut f) as u64, c.id);
        starts.push(word(&mut f));
    }
    starts.push(f.get_ref().metadata().unwrap().len() as usize);
    assert_eq!(starts[0], 16 + 16 * data.len());
    data.iter()
        .zip(starts.windows(2))
        .map(|(c, z)| {
            let size = z[1] - z[0];
            assert_eq!(size % 8, 0);
            assert_eq!(size > 0, c.eligible());
            Bridge::load(size / 8, &mut f)
        })
        .collect()
}

#[derive(PartialEq, Eq, Debug, Default, Clone)]
struct Observation {
    bits: u32,
    work: u64,
    calls: u64,
    peak: u64,
    reads: u64,
    labels: u64,
    degrees: u64,
}
fn bits(y: &[bool]) -> u32 {
    assert_eq!(y.len(), 20);
    y.iter().enumerate().map(|(i, &v)| u32::from(v) << i).sum()
}
fn record(q: ResultSet) -> Observation {
    Observation {
        bits: bits(&q.result.answers),
        work: q.result.work,
        calls: q.result.visits,
        peak: q.result.peak_bytes,
        reads: q.reads,
        labels: q.labels,
        degrees: q.degrees,
    }
}
fn log(w: &mut impl Write, pass: usize, job: Job, ns: u128, row: &Observation, best: u64) {
    let Job {
        case,
        policy,
        mode,
        layout,
        flip,
    } = job;

    let Observation {
        bits,
        work,
        calls,
        peak,
        reads,
        labels,
        degrees,
    } = row;
    writeln!(w,"{pass}\t{case}\t{mode}\t{policy}\t{flip}\t{layout}\t{ns}\t{bits}\t{work}\t{calls}\t{peak}\t{reads}\t{labels}\t{degrees}\t{best}").unwrap();
}
fn qualify(data: &[Sample], cores: &[Bridge], w: &mut impl Write) {
    for (case, c) in data.iter().enumerate() {
        let views = c.views();
        for (k, pairs) in c.q.iter().enumerate() {
            let rev = k % 2 == 1;
            let mut anchor = None;
            for (layout, table) in views.iter().enumerate() {
                let run = |mode, check| solve::run(table, &cores[case], rev, pairs, mode, check);
                let mut results = Vec::new();
                let mut opt = [0; MODES];
                for mode in 0..MODES {
                    let row = record(run(mode, false));
                    if matches!(mode, 4..=7) {
                        let proof = run(mode, true);
                        let bound = proof.result.opt.unwrap();
                        assert_eq!(bits(&proof.result.answers), row.bits);
                        assert_eq!(proof.result.work, row.work);
                        assert!(bound > 0 && bound <= row.work && row.work <= 2 * bound);
                        opt[mode] = bound;
                    }
                    let job = Job {
                        case,
                        mode,
                        policy: k / 2,
                        flip: k % 2,
                        layout,
                    };
                    log(w, 0, job, 0, &row, opt[mode]);
                    results.push(row);
                }
                let first = results[0].bits;
                assert!(results.iter().all(|q| q.bits == first));
                assert_eq!(opt[4], opt[5]);
                assert_eq!(opt[6], opt[7]);
                assert!(opt[6] <= opt[4]);
                assert!(results[5].work <= results[4].work);
                assert!(results[6].work <= results[4].work);
                assert_eq!(results[6].work, results[7].work);
                assert!(results[8].work <= results[0].work);

                if let Some((ref previous, ref optimum)) = anchor {
                    assert_eq!(previous, &results);
                    assert_eq!(optimum, &opt);
                } else {
                    anchor = Some((results, opt));
                }
            }
        }
    }
}

fn measured(data: &[Sample], cores: &[Bridge], w: &mut impl Write) {
    let views: Vec<_> = data.iter().map(Sample::views).collect();
    let eligible: Vec<_> = data.iter().map(Sample::eligible).collect();
    let warm = order::schedule(&eligible, MODES, 81901);
    let mut first = order::schedule(&eligible, MODES, 81902);
    if warm.last().unwrap().case == first[0].case {
        first.swap(0, 1);
    }
    let mut second: Vec<_> = first.iter().rev().copied().collect();
    second.swap(0, 1);
    let mut seen = vec![None; data.len() * 3 * 8 * MODES];
    for (pass, order) in [warm, first, second].into_iter().enumerate() {
        assert_eq!(order.len(), 4944 * MODES);
        let mut records = Vec::with_capacity(order.len());
        for job in order {
            let Job {
                case,
                mode,
                policy,
                flip,
                layout,
            } = job;
            let table = &views[case][layout];
            let core = &cores[case];
            let pairs = &data[case].q[policy * 2 + flip];
            let t = Instant::now();
            let result =
                std::hint::black_box(solve::run(table, core, flip != 0, pairs, mode, false));
            let elapsed = t.elapsed().as_nanos();
            records.push((job, elapsed, record(result)));
        }
        for (job, ns, row) in records {
            log(w, pass, job, ns, &row, 0);
            let idx =
                (((job.case * 3 + job.layout) * 4 + job.policy) * 2 + job.flip) * MODES + job.mode;
            if pass == 0 {
                assert!(seen[idx].replace(row).is_none());
            } else {
                assert_eq!(seen[idx], Some(row));
            }
        }
        w.flush().unwrap();
        eprintln!("completed pass {pass}");
    }
}

fn main() {
    READER.set(3).unwrap();
    let a: Vec<_> = std::env::args().skip(1).collect();
    if a.len() == 3 && a[0] == "build" {
        let dest = Path::new(&a[1]);
        std::fs::create_dir(dest).unwrap();
        for (label, layout) in LAYOUT.into_iter().zip([1, 2, 6]) {
            eprintln!("building {label}");
            image::build(Path::new(&a[2]), &dest.join(format!("{label}.idx")), layout);
        }
        return;
    }
    assert!(a.len() == 5 && matches!(a[0].as_str(), "qualify" | "measure"));
    let data = inputs(Path::new(&a[1]), Path::new(&a[2]));
    if a[0] == "measure" {
        assert_eq!(data.len(), 384);
        assert_eq!(data.iter().filter(|q| q.eligible()).count(), 28);
    }
    let site = Path::new(&a[3]);
    if a[0] == "qualify" {
        std::fs::create_dir(site).unwrap();
        freeze(&data, site);
    }
    let cores = reopen(&data, site);
    let mut out = writer(Path::new(&a[4]));
    writeln!(out,"pass\tcase\tmode\tpolicy\tflip\tlayout\tns\tbits\twork\tcalls\tpeak\treads\tlabels\tdegrees\topt").unwrap();
    match a[0].as_str() {
        "qualify" => qualify(&data, &cores, &mut out),
        "measure" => measured(&data, &cores, &mut out),
        _ => panic!("use qualify or measure"),
    }
    out.flush().unwrap();
}
