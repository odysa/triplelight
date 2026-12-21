//! A standalone driver compiled against a verbatim copy of reader/fetch.rs.
//! The Python caller supplies start/length pairs and verifies the entire
//! ordered read log with an independent optimizer.
use std::io::{self, BufRead};

const READ_BYTES: usize = 256 << 10;

mod disk_index {
    #[derive(Clone, Copy)]
    pub(super) struct BlockMeta {
        pub(super) offset: u64,
        pub(super) length: u32,
        pub(super) checksum: u32,
    }
}

mod fetch;

fn main() -> io::Result<()> {
    let policy = fetch::configured();
    for line in io::stdin().lock().lines() {
        let row = line?;
        let mut fields = row.split_whitespace();
        let mut blocks = Vec::new();
        let mut windows = Vec::new();
        while let Some(value) = fields.next() {
            let offset: u64 = value.parse().unwrap();
            let length: u32 = fields.next().unwrap().parse().unwrap();
            let rank = blocks.len();
            blocks.push(disk_index::BlockMeta {
                offset,
                length,
                checksum: rank as u32,
            });
            windows.push(rank..rank + 1);
        }
        let mut log = String::new();
        let mut visits = 0;
        let served = fetch::read(
            &blocks,
            &windows,
            policy,
            |offset, data| {
                assert!(data.len() <= READ_BYTES);
                log.push_str(&format!(" {offset} {}", data.len()));
                for (i, byte) in data.iter_mut().enumerate() {
                    *byte = ((offset + i as u64) % 251) as u8;
                }
                Ok(())
            },
            |rank, bytes| {
                let block = blocks[rank];
                assert_eq!(rank, visits);
                assert_eq!(block.checksum as usize, rank);
                assert_eq!(block.length as usize, bytes.len());
                for (i, &byte) in bytes.iter().enumerate() {
                    assert_eq!(byte, ((block.offset + i as u64) % 251) as u8);
                }
                visits += 1;
                Ok(())
            },
        )?;
        if served {
            assert_eq!(visits, blocks.len());
            println!("ok{log}");
        } else {
            assert!(log.is_empty() && visits == 0);
            println!("declined");
        }
    }
    Ok(())
}
