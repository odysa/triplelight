"""Darwin process counters for the owned diagnostic child only."""
from ctypes import CDLL, POINTER, Structure, byref, c_int, c_uint32, c_uint64, c_uint8, get_errno, sizeof
import sys


class Usage(Structure):
    # RUSAGE_INFO_V2 from the installed Darwin sys/resource.h.
    _fields_ = [("uuid", c_uint8 * 16), ("user", c_uint64), ("system", c_uint64),
                ("wakeups", c_uint64 * 2), ("pageins", c_uint64),
                ("wired", c_uint64), ("resident", c_uint64), ("footprint", c_uint64),
                ("other_task_and_child_counters", c_uint64 * 8),
                ("disk_read", c_uint64), ("disk_write", c_uint64)]


class Base(Structure):
    _fields_ = [("numer", c_uint32), ("denom", c_uint32)]


class Meter:
    def __init__(self):
        if sys.platform != "darwin" or sizeof(Usage) != 160:
            raise RuntimeError("requires the Darwin rusage_info_v2 ABI")
        lib = CDLL(None, use_errno=True)
        self.base = Base()
        lib.mach_timebase_info.argtypes = [POINTER(Base)]
        lib.mach_timebase_info.restype = c_int
        if lib.mach_timebase_info(byref(self.base)) or not self.base.denom:
            raise RuntimeError("Mach time base unavailable")
        self.read = lib.proc_pid_rusage
        self.read.argtypes = [c_int, c_int, POINTER(Usage)]
        self.read.restype = c_int

    def usage(self, pid):
        record = Usage()
        if self.read(pid, 2, byref(record)):
            raise OSError(get_errno(), "cannot read child usage")
        return record

    def resident(self, pid):
        record = self.usage(pid)
        return record.resident, record.footprint

    def observe(self, pid):
        record = self.usage(pid)
        ticks = record.user + record.system
        return (ticks * self.base.numer // self.base.denom, record.disk_read, record.pageins)
