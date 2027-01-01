set -eu
export SECS=120
modes=both-4096,sparse-4096,low-4096,either-4096
TRACE=1 python3 -B run.py trace "$modes" 1 >trace.log 2>&1
python3 -B run.py small "$modes" 4 >small.log 2>&1
python3 -B run.py large both-4096,either-4096 1 >large.log 2>&1
