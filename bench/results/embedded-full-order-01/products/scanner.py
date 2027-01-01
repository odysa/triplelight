"""Use the same trusted HDT count algorithm over a variable-size atom roster."""

from pathlib import Path
import sys

s = Path(sys.argv[1]).read_text()
begin = s.index("    string endpoint;")
end = s.index("    struct Group")
s = (
    s[:begin]
    + """    unsigned cases;
    assert(cin >> cases && cases > 0 && cases < 4096);
    vector<uint64_t> result(cases+1);
"""
    + s[end:]
)
assert s.count("n<=280") == 2
print(s.replace("n<=280", "n<=cases").replace("single_bgps/", "atom/"), end="")
