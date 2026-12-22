//! A consumer folds two aligned label streams while the reader
//! validates the placement. Its state remains private until success.
use super::{
    axis::{Bound, Columns},
    guard, Endpoints, Input, Work,
};
use std::io;

pub(in crate::adaptive) trait Receiver {
    /// The domain upper bound and the run lower bound refer to the
    /// same physical carrier, independent of the owner direction.
    fn start(&mut self, major: usize, domain: Option<(usize, usize)>, w: &mut Work);
    fn visit(&mut self, owner: u64, code: u64, carrier: u64, w: &mut Work);
    fn finish(&mut self, w: &mut Work);
}

impl Endpoints {
    /// A sorted dictionary pair leaves its matrix to the regular reader.
    /// All other parts are consumed here, even those with no receiver.
    pub(in crate::adaptive) fn messages<'a, I: ExactSizeIterator<Item = bool>>(
        src: &mut Input<'a>,
        n: usize,
        mut receiver: Option<&mut impl Receiver>,
        w: &mut Work,
        boundaries: impl FnOnce(&mut Input<'a>, usize, usize, &mut Work) -> io::Result<I>,
    ) -> io::Result<Option<Self>> {
        let columns = Columns::read(src, n)?;
        columns.reading().charge(w);
        let Bound {
            major,
            peer,
            values,
        } = match columns {
            Columns::Labels(axes) => return Ok(Some(Self::ranked(axes))),
            Columns::Bound(bound) => bound,
        };
        let ends = boundaries(src, major, peer.len(), w)?;
        guard(ends.len() == n && peer.len() <= n)?;
        let mut owners = receiver.as_ref().map(|_| peer.sweep(w));
        if let Some(sink) = &mut receiver {
            let domain = values.domain().map(|(classes, literals)| {
                // Within one list equal neighbors are impossible. With
                // links, every continuation is explicitly marked.
                let runs = if values.link_bytes() != 0 {
                    literals
                } else {
                    n - peer.len() + 1
                };
                (classes, runs)
            });
            sink.start(major, domain, w);
        }
        let first = values.scan_header().0;
        let mut owner = None;
        let mut validation = Work::default();
        let (_, count) = values.validated(ends, &mut validation, |slot| {
            if let Some(sink) = &mut receiver {
                if owner.is_none() {
                    owner = owners.as_mut().and_then(Iterator::next);
                    guard(owner.is_some())?;
                }
                let carrier = first
                    .checked_add(slot.value)
                    .ok_or(io::ErrorKind::InvalidData)?;
                sink.visit(owner.unwrap(), slot.code, carrier, w);
                if slot.end {
                    owner = None;
                }
            }
            Ok(())
        })?;
        w.read_bytes += validation.read_bytes;
        guard(count == peer.len() && owner.is_none())?;
        if let Some(sink) = receiver {
            sink.finish(w);
        }
        Ok(None)
    }
}
