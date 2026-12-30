//! Standalone offline TLSEG001 rewrite and TLHELD01 numeric stream audit.
#![forbid(unsafe_code)]

mod base;
mod bits;
mod census;
mod helpers;
mod lanes;
mod radix;
mod wire;
use helpers::{lower, top};

fn main() -> std::io::Result<()> {
    census::run(&std::env::args().skip(1).collect::<Vec<_>>())
}
