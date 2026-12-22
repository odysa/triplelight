//! POSIX process CPU time for the standalone comparator only.
//! Structural checks call neither clock. The measured mode charges
//! the independent answer comparison inside each visit.
use std::io;
use std::time::Instant;

#[cfg(not(all(
    target_pointer_width = "64",
    any(target_os = "linux", target_os = "macos")
)))]
compile_error!("the prefix comparator requires a 64-bit Linux or macOS POSIX clock");

#[repr(C)]
#[derive(Default)]
struct Time {
    seconds: i64,
    nanos: i64,
}

fn process_ns() -> io::Result<u64> {
    #[cfg(target_os = "linux")]
    const PROCESS: i32 = 2;
    #[cfg(target_os = "macos")]
    const PROCESS: i32 = 12;
    unsafe extern "C" {
        fn clock_gettime(id: i32, result: *mut Time) -> i32;
    }
    let mut value = Time::default();
    // SAFETY: the supported 64-bit POSIX targets represent timespec as
    // two signed 64-bit fields. result is aligned, initialized, writable
    // and live for this call. clock_gettime does not retain the pointer.
    if unsafe { clock_gettime(PROCESS, &mut value) } != 0 {
        return Err(io::Error::last_os_error());
    }
    if value.seconds < 0 || !(0..1_000_000_000).contains(&value.nanos) {
        return Err(io::Error::other("invalid process clock sample"));
    }
    Ok(value.seconds as u64 * 1_000_000_000 + value.nanos as u64)
}

pub(super) struct Timer(Option<(Instant, u64)>);

impl Timer {
    pub(super) fn start(measure: bool) -> io::Result<Self> {
        Ok(Self(if measure {
            Some((Instant::now(), process_ns()?))
        } else {
            None
        }))
    }

    pub(super) fn elapsed(self) -> io::Result<[u64; 2]> {
        let Some((wall, cpu)) = self.0 else {
            return Ok([0, 0]);
        };
        let ns = process_ns()?
            .checked_sub(cpu)
            .ok_or_else(|| io::Error::other("CPU clock decreased"))?;
        Ok([wall.elapsed().as_nanos() as u64, ns])
    }
}
