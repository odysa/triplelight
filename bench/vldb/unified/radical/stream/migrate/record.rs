//! Deliver one contiguous sorted sequence per head in creation order.
//! A sink may retain a short ticket instead of the full expiring label.
use super::{serial::Recorder, Label};
use std::io;

pub(super) trait Sink {
    type Token: Copy;
    fn token(&mut self, key: Label) -> io::Result<Self::Token>;
    fn push(&mut self, token: Self::Token) -> io::Result<()>;
}

#[derive(Clone, Copy, Default)]
pub(super) struct Extent {
    pub begin: u32,
    pub end: u32,
}

pub(super) struct Delivery<A: Sink> {
    sink: A,
    chains: Vec<(A::Token, u32)>,
    heads: Vec<Extent>,
}

impl<A: Sink> Delivery<A> {
    pub fn new(sink: A) -> Self {
        Self {
            sink,
            chains: Vec::new(),
            heads: Vec::new(),
        }
    }
    pub fn finish(self) -> (A, Vec<Extent>) {
        (self.sink, self.heads)
    }
}

impl<A: Sink> Recorder for Delivery<A> {
    const REPLAY: bool = true;

    fn expire(&mut self, key: Label, prior: u32) -> io::Result<u32> {
        self.chains.push((self.sink.token(key)?, prior));
        Ok(self.chains.len() as u32)
    }
    fn flush(&mut self, mut chain: u32) -> io::Result<u32> {
        let mut n = 0;
        while chain != 0 {
            let (token, prior) = self.chains[chain as usize - 1];
            self.sink.push(token)?;
            chain = prior;
            n += 1;
        }
        Ok(n)
    }
    fn complete_rank(&mut self) {
        self.chains.clear();
    }
    fn direct(&mut self, key: Label) -> io::Result<()> {
        let token = self.sink.token(key)?;
        self.sink.push(token)
    }
    fn allocate(&mut self, heads: usize) {
        self.heads.resize(heads, Extent::default());
    }
    fn bind(&mut self, record: usize, first: u32, len: u32) {
        self.heads[record] = Extent {
            begin: first,
            end: first + len,
        };
    }
}
