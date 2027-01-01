#include "hdt.hpp"

// Trusted snapshot only. The second failure emerged late in the roster.
int main(int argc, char **argv) {
    assert(argc == 2);
    int fd = open(argv[1], O_RDONLY);
    assert(fd >= 0);
    auto size = lseek(fd, 0, SEEK_END);
    Byte pos = static_cast<Byte>(mmap(nullptr, size, PROT_READ, MAP_PRIVATE, fd, 0));
    assert(pos != MAP_FAILED);
    control(pos, 1);
    assert(control(pos, 2) == "length=1683;");
    pos += 1683;
    control(pos, 3);
    Dict shared(pos), subject(pos), predicate(pos), object(pos);
    string endpoint;
    assert(cin >> endpoint && (cin >> ws).eof());
    assert(!shared.find(endpoint) && !subject.find(endpoint) && !object.find(endpoint));
    cout << "paths/431 absent_endpoint\n";
}
