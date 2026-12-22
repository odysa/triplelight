//! Standalone two-feed construction. Paths may be FIFOs. Use "-" for
//! one stdin source. A proof run can compare with a saved A47 image.
#[path = "../contract.rs"]
pub mod contract;
#[path = "mod.rs"]
pub mod succinct;

use std::{
    env,
    fs::File,
    io::{self, BufReader, BufWriter, Read, Write},
    str::FromStr,
};
use succinct::feed::{Builder, Pos, Receipt};

const USAGE: &str = "stream verify IMAGE GRANT_MIB | stream preflight N SUBJECT_BOUND GRANT_MIB | stream (build|compare) N SUBJECT_BOUND GRANT_MIB POS SPO IMAGE [--canonical-pos]";

fn usage() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, USAGE)
}

fn number<T: FromStr>(value: &str) -> io::Result<T> {
    value.parse().map_err(|_| usage())
}

fn input(path: &str) -> io::Result<Box<dyn Read>> {
    if path == "-" {
        return Ok(Box::new(io::stdin().lock()));
    }
    Ok(Box::new(File::open(path)?))
}

struct Compare(BufReader<File>);

impl Write for Compare {
    fn write(&mut self, input: &[u8]) -> io::Result<usize> {
        let mut temp = [0; 4096];
        let n = temp.len().min(input.len());
        self.0.read_exact(&mut temp[..n])?;
        if input[..n] != temp[..n] {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "different image",
            ));
        }
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

fn write_receipt(mode: &str, receipt: Receipt, bounds: [u64; 3], grant: u64) {
    let mut inventory = receipt
        .inventory
        .map(|cost| format!(",\"inventory\":{cost}"))
        .unwrap_or_default();
    if receipt.singleton {
        inventory.push_str(",\"singleton\":true");
    }
    if receipt.clipped {
        inventory.push_str(",\"clipped\":true");
    }
    let size = receipt.size;
    let total = size.payload + size.navigation + size.replicas + size.framing;
    println!(
        concat!(
            "{{\"action\":\"{}\",\"distinct\":{},\"pos_records\":{},\"spo_records\":{},",
            "\"stamp\":\"{:016x}\",\"groups\":{},\"alphabet\":{:?},\"projected\":{},",
            "\"array_bytes\":{:?},\"grant\":{},\"payload\":{},\"navigation\":{},",
            "\"replicas\":{},\"framing\":{},\"total\":{}{}}}"
        ),
        mode,
        receipt.distinct,
        receipt.pos_records,
        receipt.spo_records,
        receipt.stamp,
        receipt.groups,
        receipt.alphabet,
        receipt.projected,
        bounds,
        grant,
        size.payload,
        size.navigation,
        size.replicas,
        size.framing,
        total,
        inventory
    );
}

fn verify(image: &str, mib: &str) -> io::Result<()> {
    use contract::{Index, Work};
    let mut file = File::open(image)?;
    let bytes = usize::try_from(file.metadata()?.len()).map_err(|_| usage())?;
    let grant = number::<u64>(mib)?.checked_mul(1 << 20).ok_or_else(usage)?;
    let index = succinct::Relation::open_reader(&mut file, bytes, grant)?;
    let distinct = index.count([0, 1, 2], &[], &mut Work::default());
    let size = index.size();
    if size.payload + size.navigation + size.replicas + size.framing != bytes as u64 {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "inconsistent image length",
        ));
    }
    println!(
        "{{\"action\":\"verify\",\"distinct\":{distinct},\"total\":{bytes},\"grant\":{grant}}}"
    );
    Ok(())
}

fn main() -> io::Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    if let [mode, image, mib] = &args[..] {
        if mode == "verify" {
            return verify(image, mib);
        }
    }
    let [mode, n, s, mib, rest @ ..] = &args[..] else {
        return Err(usage());
    };
    let grant = number::<u64>(mib)?.checked_mul(1 << 20).ok_or_else(usage)?;
    let plan = Builder::new(number(n)?, number(s)?)?;
    let bounds = plan.array_bytes();
    let eligible = bounds.into_iter().all(|b| b <= grant);
    if mode == "preflight" && rest.is_empty() {
        println!("{{\"array_bytes\":{bounds:?},\"grant\":{grant},\"eligible\":{eligible}}}");
        if eligible {
            return Ok(());
        }
    }
    if !eligible {
        return Err(io::Error::new(
            io::ErrorKind::OutOfMemory,
            "stream array grant exceeded",
        ));
    }
    let [pos, spo, image, flags @ ..] = rest else {
        return Err(usage());
    };
    let format = match flags {
        [] => Pos::Physical,
        [f] if f == "--canonical-pos" => Pos::Canonical,
        _ => return Err(usage()),
    };
    if pos == "-" && spo == "-" {
        return Err(usage());
    }
    let run =
        |writer: &mut dyn Write| plan.write(grant, format, || input(pos), || input(spo), writer);
    let receipt = match mode.as_str() {
        "build" => {
            let mut file = BufWriter::with_capacity(1 << 20, File::create_new(image)?);
            let result = run(&mut file)?;
            file.flush()?;
            file.get_ref().sync_all()?;
            result
        }
        "compare" => {
            let mut reference = Compare(BufReader::new(File::open(image)?));
            let result = run(&mut reference)?;
            if reference.0.read(&mut [0])? != 0 {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "reference has extra bytes",
                ));
            }
            result
        }
        _ => return Err(usage()),
    };
    write_receipt(mode, receipt, bounds, grant);
    Ok(())
}
