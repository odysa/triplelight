"""Generate the ignored native capture harness in memory."""
from .workloads import graphs

HEADER = r'''//! Opt-in native trace capture for fixed graph challenges. No oracle logic.
//! Use a fresh output directory and one test thread.
use super::*;
use super::protocol::{Race, Ratio};
use std::io::Write;

struct Fixture {
    name: &'static str,
    edges: &'static [[u64;2]],
    roots: &'static [u64],
    goal: u64,
    star: bool,
    known: bool,
    extra: &'static [[u64;3]],
}

#[test]
#[ignore = "explicit private composite trace capture"]
fn capture_composite_oracle() {
    let output = std::path::PathBuf::from(
        std::env::var_os("TL_COMPOSITE_OUT").expect("set a new output directory"));
    std::fs::create_dir(&output).unwrap();
    let mut answers = std::fs::OpenOptions::new().create_new(true).write(true)
        .open(output.join("answers.jsonl")).unwrap();
    for fixture in FIXTURES {
        for price in [Ratio::Quarter, Ratio::Equal, Ratio::Double] {
            for meeting in [false,true] {
                for reverse in [false,true] {
                    for inverse in [false,true] {
                        let schedule = Race::Composite { meeting,price };
                        let mut cfg = options(Mode::Rolling { reverse,schedule });
                        cfg.trace = Some(output.join("trace.jsonl"));
                        cfg.log = Some(output.join("meters.jsonl"));
                        let edges: Vec<_> = fixture.edges.iter().map(|&[x,y]| {
                            if reverse != inverse { [y,8,x] } else { [x,8,y] }
                        }).chain(fixture.extra.iter().copied()).collect();
                        let db = Triples::new(&edges);
                        let mut walk = link(inverse,fixture.star);
                        if !fixture.known { walk.predicate = None; }
                        let mut batch = Crj::new(&db, walk, &cfg, None, 0, None).unwrap();
                        let mut rows: Vec<Row> = fixture.roots.iter().enumerate().map(|(i,&x)| {
                            let (s,t) = if reverse { (fixture.goal,x) } else { (x,fixture.goal) };
                            vec![TermId(s),TermId(t),TermId(i as u64 + 1)]
                        }).collect();
                        let ok = batch.filter(&mut rows, (0,1)).is_some();
                        batch.finish_producer(fixture.roots.len(),ok);
                        let triples: Vec<_> = rows.iter().map(|row| {
                            assert_eq!(row.len(),3);
                            [row[0].0,row[1].0,row[2].0]
                        }).collect();
                        writeln!(answers,
                            r#"{{"case":"{}-{}-i{}","ok":{},"rows":{:?}}}"#,
                            fixture.name,cfg.name(cfg.mode),u8::from(inverse),ok,triples).unwrap();
                    }
                }
            }
        }
    }
    answers.flush().unwrap();
}

const FIXTURES: &[Fixture] = &[
'''


def arrays(rows):
    parts=[str(list(row)) for row in rows]
    return ",\n            ".join(", ".join(parts[i:i+6]) for i in range(0,len(parts),6))


def rust():
    sections = [HEADER]
    for g in graphs():
        sections.append(f'''    Fixture {{
        name: "{g.name}",
        edges: &[
            {arrays(g.arcs)}
        ],
        roots: &{list(g.roots)}, goal: {g.goal},
        star: {str(g.star).lower()}, known: {str(g.known).lower()},
        extra: &[{arrays(g.others)}],
    }},
''')
    return "".join(sections)+"];\n"
