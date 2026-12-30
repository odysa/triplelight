//! The rule stream covers complete consecutive tight intervals.
use crate::{check, invalid};
use std::io::{self, BufRead, Read};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum Kind {
    Forced,
    Row,
    Col,
    High,
    Low,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct Rule {
    pub start: u32,
    pub stop: u32,
    pub kind: Kind,
    pub row: u32,
    pub col: u32,
}

impl Rule {
    pub(crate) fn probes(self, row: bool, d: u32) -> bool {
        let pivot = if row { self.row } else { self.col };
        match self.kind {
            Kind::Forced => false,
            Kind::Row => row && d != pivot,
            Kind::Col => !row && d != pivot,
            Kind::High => d < pivot,
            Kind::Low => d > pivot,
        }
    }
}

pub(crate) struct Plans<T> {
    source: T,
    next: Option<(usize, Rule)>,
}

fn number(raw: &str) -> io::Result<u32> {
    let n = raw.parse::<u32>().map_err(|_| invalid("policy integer"))?;
    check(n.to_string() == raw && n <= 300_000_000, "threshold range")?;
    Ok(n)
}

impl<T: BufRead> Plans<T> {
    pub(crate) fn open(mut source: T) -> io::Result<Self> {
        let mut buf = Vec::new();
        source.by_ref().take(128).read_until(b'\n', &mut buf)?;
        check(buf == b"frame\ts\tt\tkind\trow\tcol\n", "policy heading")?;
        let mut out = Self { source, next: None };
        out.advance()?;
        Ok(out)
    }

    fn advance(&mut self) -> io::Result<()> {
        let mut buf = String::new();
        self.source.by_ref().take(128).read_line(&mut buf)?;
        if buf.is_empty() {
            self.next = None;
            return Ok(());
        }
        let row = buf
            .strip_suffix('\n')
            .ok_or_else(|| invalid("policy line"))?;
        let fields = row.split('\t').collect::<Vec<_>>();
        let [i, s, t, tag, a, b] = fields.as_slice() else {
            return Err(invalid("policy width"));
        };
        let kind = match *tag {
            "forced" => Kind::Forced,
            "row" => Kind::Row,
            "col" => Kind::Col,
            "high" => Kind::High,
            "low" => Kind::Low,
            _ => return Err(invalid("policy kind")),
        };
        self.next = Some((
            number(i)? as usize,
            Rule {
                start: number(s)?,
                stop: number(t)?,
                kind,
                row: number(a)?,
                col: number(b)?,
            },
        ));
        Ok(())
    }

    pub(crate) fn frame(&mut self, i: usize, rows: u32) -> io::Result<Vec<Rule>> {
        let mut rules = Vec::new();
        let mut next = 0;
        let mut forced = false;
        while let Some((j, r)) = self.next {
            if i != j {
                break;
            }
            check(
                r.start == next && r.stop > r.start && r.stop <= rows && rules.len() < 50000,
                "policy boundaries",
            )?;
            check(!forced || r.kind != Kind::Forced, "uncoalesced forced span")?;
            next = r.stop;
            forced = r.kind == Kind::Forced;
            rules.push(r);
            self.advance()?;
        }
        check(next == rows, "missing policy")?;
        Ok(rules)
    }

    pub(crate) fn finish(self) -> io::Result<()> {
        check(self.next.is_none(), "trailing policy")
    }
}
