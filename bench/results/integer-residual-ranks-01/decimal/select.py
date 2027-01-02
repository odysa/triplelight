import sys
from pathlib import Path

s = Path(sys.argv[1]).read_text()
i = s.index("        if ((p == 200")
j = s.index("        ++counts[p]", i)
s = (
    s[:i]
    + """        if (p==950 || p==1452 || p==93) {
            require(fprintf(sample,"%u\\t%u\\t%u\\t%s\\n",p,subject,o,kind[o]==1?lexical[index[o]].c_str():"?") > 0);
        }
"""
    + s[j:]
)
s = s[: s.index("    FILE *out =")] + "    return fflush(stdout) != 0;\n}\n"
Path("select.cpp").write_text(s)
if not Path("samples.tsv").exists():
    sys.exit(0)
s = (
    s[: s.index("    std::vector<std::string> names")]
    + """    words(data + 597161038, 6296934570ULL, objects, [&](unsigned i, const std::string &s) {
        switch(i+shared) {
"""
    + "".join(
        "case " + str(int(x.split()[2])) + ":\n"
        for x in Path("samples.tsv").read_text().splitlines()
        if x.endswith("?")
    )
    + """printf("%u %s\\n",i+shared,s.c_str());
        }
    });
}
"""
)
Path("names.cpp").write_text(s)
