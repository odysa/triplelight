// The driver supplies the same raw graph reader used by the prefix controls.
// Output only ordinal ranks. Empty owners count for admission and never enter
// the ordered register, so they are represented by a count.
use std::collections::{BTreeSet, HashMap, HashSet};
use std::io::{self, Read};

#[derive(Clone, Copy, Debug, PartialEq)]
enum Mode {
    Raw,
    Group,
}

fn emit(g: &Graph, d: usize, mode: Mode, factor: &[(u64, u64)]) {
    let mut seen = HashSet::new();
    let mut order = Vec::new();
    for &(id, mass) in factor {
        if mass > 0 {
            let key = g.key(mode, d, g.ranks[&id]);
            if seen.insert(key) && key < g.minimum.len() {
                order.push(key);
            }
        }
    }
    let sorted: BTreeSet<_> = order.iter().copied().collect();
    let ranks: HashMap<_, _> = sorted
        .into_iter()
        .enumerate()
        .map(|(i, x)| (x, i))
        .collect();
    print!("{mode:?} {d} {}", seen.len());
    for key in order {
        print!(" {}", ranks[&key]);
    }
    println!();
}

fn main() -> io::Result<()> {
    let mut text = String::new();
    io::stdin().read_to_string(&mut text)?;
    let mut fields = text.split_whitespace().map(|v| v.parse::<u64>().unwrap());
    let predicate = fields.next().unwrap();
    let joint = fields.next().unwrap() == 1;
    let g = Graph::read(&std::env::args().nth(1).unwrap(), predicate, joint);
    for (d, lists) in g.lists.iter().enumerate() {
        assert_eq!(lists.len(), g.minimum.len() + 1);
        let size = fields.next().unwrap();
        let factor: Vec<_> = (0..size)
            .map(|_| (fields.next().unwrap(), fields.next().unwrap()))
            .collect();
        for mode in [Mode::Raw, Mode::Group] {
            emit(&g, d, mode, &factor);
        }
    }
    assert!(fields.next().is_none());
    Ok(())
}
