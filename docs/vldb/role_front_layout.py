"""Print a standalone Rust layout probe using only the declarations from the pinned reader."""

import re
import subprocess


SOURCE = "973cb44a69d03efcf5f754e8e216c7eca057ed6d"
ROOT = "bench/vldb/unified/"
REACH = "hybrid/reach/"


def declarations(path, names):
    content = subprocess.check_output(["git", "show", SOURCE+":"+ROOT+path+".rs"], text=True)
    for name in names.split():
        prefix = r"^(?:pub(?:\([^)]+\))?\s+)?"
        found = re.search(prefix+r"((?:struct|type|enum) "+name+r"\b.*?(?:;$|^\}))",
                          content, re.MULTILINE | re.DOTALL)
        if not found:
            raise ValueError((path, name))
        yield re.sub(r"pub(?:\([^)]+\))?\s+", "", found[1])


def baseline():
    for path, names in (
        ("contract", "Order"),
        ("succinct/bits", "Span"),
        ("succinct/reverse", "Reverse"),
        ("succinct/scan", "Tail"),
        (REACH+"mod", "Key"),
        (REACH+"heads", "Heads"),
        (REACH+"row", "Pending Tails Row"),
        (REACH+"search", "Cursor"),
        (REACH+"witness", "Witness Store Discovery"),
        (REACH+"witness/least", "Seed Hashed Index Least"),
        (REACH+"witness/leaf", "Leaf"),
        (REACH+"witness/history", "Trail Literals"),
        (REACH+"guard", "Generation Horizon"),
        (REACH+"guard/implicit", "Lanes Implicit"),
    ):
        yield from declarations(path, names)


def probe():
    definitions = "\n".join(baseline())
    print("""#![allow(dead_code)]
use std::{cmp::Reverse as HeapKey, collections::{BinaryHeap, HashMap, HashSet, VecDeque},
          mem::{align_of, size_of}, ops::Range};
struct Front { from: usize, end: usize, head: u64, last: u64, next: u64 }
""")
    print(definitions.replace("BinaryHeap<Reverse<", "BinaryHeap<HeapKey<"))
    print("""struct BorrowedRow { heads: Heads, front: Front, tails: Tails, marked: HashSet<u64> }
struct Borrowed<W> { seen: W, flags: W }
struct BorrowedHash { first: HashMap<u64, Generation>, current: Generation }
struct WithOrder<D> {
    order: Order, todo: VecDeque<Key>, current: Option<BorrowedRow>, discovered: Discovery, reached: D,
}
struct FromMap<D> {
    todo: VecDeque<Key>, current: Option<BorrowedRow>, discovered: Discovery, reached: D,
}
fn prices<T, U>() {
    println!("{} {} {} {} {} {}", size_of::<Cursor<T>>(), size_of::<WithOrder<U>>(),
             size_of::<FromMap<U>>(), size_of::<(Key, Cursor<T>)>(),
             size_of::<(Key, WithOrder<U>)>(), size_of::<(Key, FromMap<U>)>());
}
fn main() {
    println!("old pending,next,front,align = {} {} {} {}", size_of::<Option<Pending>>(),
             size_of::<Key>(), size_of::<Front>(), align_of::<Front>());
    println!("row option old-new = {} {} {} {}", size_of::<Row>(), size_of::<BorrowedRow>(),
             size_of::<Option<Row>>(), size_of::<Option<BorrowedRow>>());
    println!("cursor then map payload per occupied slot, old order no-order");
    prices::<Implicit<u32>, Borrowed<u32>>();
    prices::<Implicit<u64>, Borrowed<u64>>();
    prices::<Implicit<Lanes>, Borrowed<Lanes>>();
    prices::<Horizon<true>, Horizon<true>>();
    prices::<Horizon<true>, BorrowedHash>();
}
""")


if __name__ == "__main__":
    probe()
