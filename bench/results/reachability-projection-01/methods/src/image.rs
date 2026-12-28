//! Self-contained image files for trusted local experiment inputs.
use super::{
    corpus,
    format::{Pairs, Table},
};
use std::{
    fs::File,
    io::{BufReader, BufWriter, Read, Seek, SeekFrom, Write},
    path::Path,
};

const SIG: u64 = u64::from_le_bytes(*b"TLSET179");
const HEADER: u64 = 32;
fn put(w: &mut impl Write, x: u64) {
    w.write_all(&x.to_le_bytes()).unwrap();
}
fn take(r: &mut impl Read) -> u64 {
    let mut b = [0; 8];
    r.read_exact(&mut b).unwrap();
    u64::from_le_bytes(b)
}
struct Builder {
    w: BufWriter<File>,
    dir: Vec<(u64, u64)>,
    n: usize,
    next: u64,
    layout: u8,
    packed: bool,
}
impl Builder {
    fn start(dest: &Path, n: usize, layout: u8, packed: bool) -> Self {
        let next = HEADER + 16 * n as u64;
        let mut w = BufWriter::with_capacity(1 << 20, File::create_new(dest).unwrap());
        w.write_all(&vec![0; next as usize]).unwrap();
        println!("slot\trows\tsubjects\tobjects\tmap_bytes\tdata_bytes\trecord_bytes\tos\trepeat");
        Self {
            w,
            dir: Vec::with_capacity(n),
            n,
            next,
            layout,
            packed,
        }
    }
    fn add(&mut self, id: u64, pairs: Vec<(u64, u64)>) {
        assert!(self.dir.last().is_none_or(|e| e.0 < id));
        let g = Pairs::renumber(&pairs);
        drop(pairs);
        let im = g.encode(self.layout, self.packed);
        let (os, repeat) = Table::open(&im).orientation();
        println!(
            "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
            self.dir.len(),
            im[3],
            g.s.len(),
            g.o.len(),
            8 * (im[4] + im[5]),
            8 * im[6],
            8 * im.len(),
            u8::from(os),
            u8::from(repeat)
        );
        self.dir.push((id, self.next));
        self.next += 8 * im.len() as u64;
        for x in im {
            put(&mut self.w, x);
        }
    }

    fn close(mut self) {
        assert_eq!(self.dir.len(), self.n);
        assert_eq!(self.w.stream_position().unwrap(), self.next);
        self.w.seek(SeekFrom::Start(0)).unwrap();
        for x in [
            SIG,
            self.n as u64,
            self.next,
            u64::from(self.layout) + 256 * u64::from(self.packed),
        ] {
            put(&mut self.w, x);
        }
        for (k, offset) in self.dir {
            put(&mut self.w, k);
            put(&mut self.w, offset);
        }
        self.w.flush().unwrap();
        self.w.get_ref().sync_all().unwrap();
        assert_eq!(self.w.get_ref().metadata().unwrap().len(), self.next);
        eprintln!("sealed\t{}", self.next);
    }
}

pub fn build(input: &Path, dest: &Path, layout: u8) {
    let cases = corpus::sample(input);
    let mut store = Builder::start(dest, cases.len(), layout, true);
    for case in cases {
        store.add(case.id, case.raw);
    }
    store.close();
}

pub struct Store {
    r: BufReader<File>,
    dir: Vec<(u64, u64)>,
    size: u64,
    flags: u64,
    pos: usize,
}
impl Store {
    pub fn read(path: &Path) -> Self {
        let f = File::open(path).unwrap();
        let size = f.metadata().unwrap().len();
        let mut r = BufReader::with_capacity(1 << 20, f);
        assert_eq!(take(&mut r), SIG);
        let n = take(&mut r);
        assert!((1..=7777).contains(&n));
        assert_eq!(take(&mut r), size);
        let flags = take(&mut r);
        assert!(flags & 255 <= 6 && flags < 512);
        let dir: Vec<_> = (0..n).map(|_| (take(&mut r), take(&mut r))).collect();
        assert_eq!(dir[0].1, HEADER + 16 * n);
        assert!(dir.windows(2).all(|w| w[0].0 < w[1].0 && w[0].1 < w[1].1));
        assert!(dir.last().unwrap().1 < size);
        Self {
            r,
            dir,
            size,
            flags,
            pos: 0,
        }
    }

    pub fn group(&mut self, id: u64) -> Vec<u64> {
        let (key, begin) = self.dir[self.pos];
        self.pos += 1;
        let end = self.dir.get(self.pos).map_or(self.size, |z| z.1);
        assert_eq!(key, id);
        assert!((end - begin) % 8 == 0 && end - begin >= 56 && end - begin <= 1 << 33);
        let mut data = Vec::with_capacity((end - begin) as usize / 8);
        for _ in 0..(end - begin) / 8 {
            data.push(take(&mut self.r));
        }
        assert_eq!(data[1], self.flags);
        Table::open(&data);
        data
    }
    pub fn close(mut self) {
        assert_eq!(self.pos, self.dir.len());
        assert_eq!(self.r.read(&mut [0u8]).unwrap(), 0);
    }
}
