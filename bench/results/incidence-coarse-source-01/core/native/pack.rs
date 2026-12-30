//! Encoder. Consume one checked SEG predicate at a time, then discard it.
//! The only output-sized structure is the final file itself.
use crate::{
    FOOTER, LIMIT, MARK, RESERVE,
    base::{Axes, Relation, Table},
    require, words,
};
use std::{
    fs::File,
    io::{self, BufWriter, Seek, SeekFrom, Write},
    os::unix::fs::FileExt,
    path::Path,
};

const META: &str =
    "i\tp\tn\tg\tsource\taxes\thot\tmode\tb\tR\thist_max\tanchors\tresidual\tframe_max";
const BUFSIZE: usize = 16 << 10;

#[inline]
fn width(x: usize) -> usize {
    (usize::BITS - x.leading_zeros()) as usize
}
fn bytes(bits: usize) -> usize {
    8 * bits.div_ceil(64)
}

struct Bits<W> {
    sink: W,
    word: u64,
    used: usize,
    total: usize,
}
impl<W: Write> Bits<W> {
    fn new(sink: W) -> Self {
        Self {
            sink,
            word: 0,
            used: 0,
            total: 0,
        }
    }
    #[inline]
    fn put(&mut self, value: usize, bits: usize) -> io::Result<()> {
        require(bits <= 32 && (value >> bits) == 0, "field out of range")?;
        self.total += bits;
        let space = 64 - self.used;
        self.word |= (value as u64) << self.used;
        if bits >= space {
            self.sink.write_all(&self.word.to_le_bytes())?;
            self.word = (value as u64) >> space;
            self.used = bits - space;
        } else {
            self.used += bits;
        }
        Ok(())
    }
    fn zeros(&mut self, mut n: usize) -> io::Result<()> {
        while n > 32 {
            self.put(0, 32)?;
            n -= 32;
        }
        self.put(0, n)
    }
    fn finish(mut self, expected: usize) -> io::Result<W> {
        require(self.total == expected, "packed bit count mismatch")?;
        if self.used > 0 {
            self.sink.write_all(&self.word.to_le_bytes())?;
        }
        Ok(self.sink)
    }
}
struct Span<'a> {
    file: &'a File,
    at: u64,
    end: u64,
}
impl Write for Span<'_> {
    fn write(&mut self, b: &[u8]) -> io::Result<usize> {
        require(
            self.at <= self.end && b.len() as u64 <= self.end - self.at,
            "lane overrun",
        )?;
        self.file.write_all_at(b, self.at)?;
        self.at += b.len() as u64;
        Ok(b.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}
#[derive(Clone, Copy)]
struct Shape {
    len: usize,
    low: usize,
    zeros: usize,
}
impl Shape {
    #[inline]
    fn new(d: usize, q: usize) -> Self {
        let len = d.min(q - 1);
        let bound = d.max(q - 1);
        if len == 0 {
            return Self {
                len: 0,
                low: 0,
                zeros: 0,
            };
        }
        let low = width(bound / len) - 1;
        Self {
            len,
            low,
            zeros: bound >> low,
        }
    }
    fn bits(self) -> usize {
        self.len * (1 + self.low) + self.zeros
    }
    fn emit(self, v: &[usize], out: &mut Bits<impl Write>) -> io::Result<()> {
        require(v.len() == self.len, "coarse vector length")?;
        for &x in v {
            out.put(x & ((1 << self.low) - 1), self.low)?;
        }
        let mut last = 0;
        for &x in v {
            let upper = x >> self.low;
            require(last <= upper && upper <= self.zeros, "coarse vector order")?;
            out.zeros(upper - last)?;
            out.put(1, 1)?;
            last = upper;
        }
        out.zeros(self.zeros - last)
    }
}
struct Layout {
    mode: u8,
    b: usize,
    r: usize,
    q: usize,
    top: [usize; 3],
    cold: usize,
    hist: usize,
    walk: usize,
    sample: usize,
    main: usize,
    tail: usize,
}
impl Layout {
    fn plan(line: &str, i: usize, p: u64, original: usize, a: &Axes) -> io::Result<Self> {
        let v = line.split('\t').collect::<Vec<_>>();
        require(v.len() == 14 && v[7].len() == 1, "plan arity")?;
        let num = |i: usize| v[i].parse::<usize>().map_err(io::Error::other);
        let n = a.len();
        let g = a.groups();
        require(
            num(0)? == i
                && num(1)? as u64 == p
                && num(2)? == n
                && num(3)? == g
                && num(4)? == original
                && num(5)? == a.bytes(),
            "plan axes mismatch",
        )?;
        let (mode, b, r) = (v[7].as_bytes()[0], num(8)?, num(9)?);
        require(
            matches!(mode, b'F' | b'H' | b'I')
                && (9..=19).contains(&b)
                && r.is_power_of_two()
                && (64..=4096).contains(&r)
                && (mode == b'I' || r == 64)
                && (mode != b'H' || g > 3),
            "plan geometry",
        )?;
        let q = n.div_ceil(1 << b);
        require(q <= 1024 && (q > 1 || b == 9), "plan block count")?;
        let mut top = [(usize::MAX, usize::MAX); 3];
        let mut hist = 0;
        for x in 0..g {
            let d = a.degree(x);
            hist += Shape::new(d, q).bits();
            let item = (usize::MAX - d, x);
            if item < top[2] {
                top[2] = item;
                top.sort_unstable();
            }
        }
        let hot = top.iter().map(|&(z, _)| usize::MAX - z).sum::<usize>();
        require(num(6)? == hot, "plan hot sum")?;
        let mut top = top.map(|(_, x)| x);
        top.sort_unstable();
        let cold = n - hot;
        let groups = (g - 1) / r;
        let walk = 8 * groups;
        let (sample, main, tail) = match mode {
            b'F' => (0, n * width(g - 1), 0),
            b'H' => (32 * (q - 1), 2 * n, cold * width(g - 4)),
            _ => ((b + 1) * groups * q, b * n, 0),
        };
        let max_hist = num(10)?;
        let anchors = walk + bytes(sample);
        let residual = bytes(main) + bytes(tail);
        require(
            bytes(hist) <= max_hist
                && num(11)? == anchors
                && num(12)? == residual
                && num(13)? == 192 + a.bytes() + max_hist + anchors + residual,
            "plan charge mismatch",
        )?;
        Ok(Self {
            mode,
            b,
            r,
            q,
            top,
            cold,
            hist,
            walk,
            sample,
            main,
            tail,
        })
    }
    fn info(&self) -> [u64; 8] {
        [
            MARK,
            self.mode as u64,
            self.b as u64,
            self.r as u64,
            self.top[0] as u64,
            self.top[1] as u64,
            self.top[2] as u64,
            self.hist as u64,
        ]
    }
    fn histogram(&self, rel: &Relation, out: &mut impl Write) -> io::Result<()> {
        let a = &rel.axes;
        let mut w = Bits::new(&mut *out);
        let mut v = Vec::with_capacity(self.q);
        if self.q > 1 {
            for x in 0..a.groups() {
                let start = a.offset(x);
                let d = a.degree(x);
                v.clear();
                if d < self.q {
                    for k in start..start + d {
                        v.push(rel.slot(k) >> self.b);
                    }
                } else {
                    let mut block = 0;
                    for k in start..start + d {
                        let goal = rel.slot(k) >> self.b;
                        while block < goal {
                            v.push(k - start);
                            block += 1;
                        }
                    }
                    v.resize(self.q - 1, d);
                }
                Shape::new(d, self.q).emit(&v, &mut w)?;
            }
        }
        w.finish(self.hist)?;
        let mut offset = 0;
        for x in 0..a.groups() {
            if x != 0 && x % self.r == 0 {
                out.write_all(&(offset as u64).to_le_bytes())?;
            }
            offset += Shape::new(a.degree(x), self.q).bits();
        }
        require(offset == self.hist, "histogram end offset")
    }
    #[inline]
    fn root(&self, x: usize) -> usize {
        if x == self.top[0] {
            1
        } else if x == self.top[1] {
            2
        } else if x == self.top[2] {
            3
        } else {
            0
        }
    }
    fn forward(&self, rel: &Relation, out: &mut impl Write) -> io::Result<()> {
        let n = rel.len();
        let g = rel.axes.groups();
        if self.mode == b'F' {
            let mut w = Bits::new(&mut *out);
            let bits = width(g - 1);
            for i in 0..n {
                w.put(rel.label(i), bits)?;
            }
            w.finish(self.main)?;
            return Ok(());
        }
        let mut samples = Bits::new(&mut *out);
        let mut cold = 0usize;
        for i in 0..n {
            if i != 0 && i & ((1 << self.b) - 1) == 0 {
                samples.put(cold, 32)?;
            }
            cold += usize::from(self.root(rel.label(i)) == 0);
        }
        require(cold == self.cold, "root mass")?;
        samples.finish(self.sample)?;
        let mut roots = Bits::new(&mut *out);
        for i in 0..n {
            roots.put(self.root(rel.label(i)), 2)?;
        }
        roots.finish(self.main)?;
        let mut tail = Bits::new(&mut *out);
        let bits = width(g - 4);
        for i in 0..n {
            let x = rel.label(i);
            if self.root(x) == 0 {
                let rank = self.top.iter().filter(|&&y| y < x).count();
                tail.put(x - rank, bits)?;
            }
        }
        tail.finish(self.tail)?;
        Ok(())
    }
    fn inverse(
        &self,
        rel: &Relation,
        out: &mut (impl Write + Seek),
        file: &File,
        main_start: u64,
    ) -> io::Result<()> {
        let n = rel.len();
        let block = 1usize << self.b;
        // Full lanes are word-aligned. Only the final lane can have padding.
        let mut lanes = Vec::with_capacity(self.q);
        let mut at = main_start;
        for j in 0..self.q {
            let end = at + bytes(self.b * block.min(n - j * block)) as u64;
            let sink = Span { file, at, end };
            lanes.push(Bits::new(BufWriter::with_capacity(BUFSIZE, sink)));
            at = end;
        }
        require(at == main_start + bytes(self.main) as u64, "lane extent")?;
        let mut samples = Bits::new(&mut *out);
        let mut counts = vec![0usize; self.q];
        for x in 0..rel.axes.groups() {
            if x != 0 && x % self.r == 0 {
                // Boundary-major order, all q block offsets for one group start.
                for &count in &counts {
                    samples.put(count, self.b + 1)?;
                }
            }
            for k in rel.axes.offset(x)..rel.axes.offset(x + 1) {
                let slot = rel.slot(k);
                let j = slot >> self.b;
                lanes[j].put(slot & (block - 1), self.b)?;
                counts[j] += 1;
            }
        }
        samples.finish(self.sample)?;
        for (j, lane) in lanes.into_iter().enumerate() {
            let len = block.min(n - j * block);
            require(counts[j] == len, "lane cardinality")?;
            let mut writer = lane.finish(len * self.b)?;
            writer.flush()?;
            require(writer.get_ref().at == writer.get_ref().end, "lane underrun")?;
        }
        require(out.stream_position()? == main_start, "sample position")?;
        out.seek(SeekFrom::Start(at))?;
        Ok(())
    }
}

pub(super) fn run(input: &Path, plan: &Path, dest: &Path) -> io::Result<()> {
    let table = Table::open(input)?;
    require(
        table.len() > 0 && std::fs::metadata(plan)?.len() <= 2 << 20,
        "bad plan or input",
    )?;
    let text = std::fs::read_to_string(plan)?;
    let mut rows = text.lines();
    require(rows.next() == Some(META), "wrong plan version")?;
    let output = File::create_new(dest)?;
    let mut out = BufWriter::with_capacity(1 << 20, &output);
    let mut directory = Vec::with_capacity(table.len());
    let mut source_bytes = 32 * (1 + table.len() as u64);
    let mut at = 0u64;
    println!(
        "i\tp\tn\tmode\tb\tR\thist_bits\thist_bytes\twalk\tsamples\tmain\ttail\tactual\tcharged"
    );
    for i in 0..table.len() {
        let p = table.predicate(i);
        let (n, original) = table.dimensions(i);
        source_bytes += original as u64;
        let charged = RESERVE + original;
        require(charged <= LIMIT, "encoder memory limit")?;
        let rel = table.once(i)?;
        let a = &rel.axes;
        let [f, v] = rel.columns_size();
        require(
            rel.len() == n && original == 128 + a.bytes() + f + v,
            "SEG source extent",
        )?;
        let shape = Layout::plan(rows.next().unwrap_or_default(), i, p, original, a)?;
        let hist = bytes(shape.hist);
        let sample = bytes(shape.sample);
        let main = bytes(shape.main);
        let tail = bytes(shape.tail);
        let size = 192 + a.bytes() + hist + shape.walk + sample + main + tail;
        require(
            at + size as u64 + 32 * (1 + table.len() as u64) <= 10_000_000_000,
            "encoded file limit",
        )?;
        a.store(p, &shape.info(), &mut out)?;
        shape.histogram(&rel, &mut out)?;
        if shape.mode == b'I' {
            let main_start = at + (size - main) as u64;
            shape.inverse(&rel, &mut out, &output, main_start)?;
        } else {
            shape.forward(&rel, &mut out)?;
        }
        require(
            out.stream_position()? == at + size as u64,
            "encoded frame extent",
        )?;
        directory.push([p, n as u64, at, size as u64]);
        at += size as u64;
        println!(
            "{i}\t{p}\t{n}\t{}\t{}\t{}\t{}\t{hist}\t{}\t{sample}\t{main}\t{tail}\t{size}\t{charged}",
            shape.mode as char, shape.b, shape.r, shape.hist, shape.walk
        );
    }
    require(rows.next().is_none(), "extra plan rows")?;
    table.unchanged()?;
    words(&mut out, directory.as_flattened())?;
    words(&mut out, &[FOOTER, table.len() as u64, table.rows(), at])?;
    out.flush()?;
    output.sync_all()?;
    require(
        output.metadata()?.len() == at + 32 * (1 + table.len() as u64)
            && table.bytes() == source_bytes,
        "incomplete file",
    )
}
