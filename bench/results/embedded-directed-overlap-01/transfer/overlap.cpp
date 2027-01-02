#include "hdt.hpp"
#include <array>
#ifdef NDEBUG
#error Assertions required
#endif

// A reverse driver visits one bridge posting for each subject having
// any A value. Its cache sees every B object once per incident subject,
// even if that object cannot pass a type guard.
int main(int argc, char **argv) {
    assert(argc == 2);
    int fd = open(argv[1], O_RDONLY);
    assert(fd >= 0);
    auto size = lseek(fd, 0, SEEK_END);
    auto base = static_cast<Byte>(mmap(nullptr, size, PROT_READ, MAP_PRIVATE, fd, 0));
    assert(base != MAP_FAILED);
    Byte pos = base;
    control(pos, 1);
    assert(control(pos, 2) == "length=1683;");
    pos += 1683;
    control(pos, 3);
    Dict shared(pos), subject(pos), predicate(pos), object(pos);
    assert(control(pos, 4).find("order=1;") != string::npos);
    Packed y(pos, true), z(pos, true), p(pos), o(pos);
    assert(pos == base + size && p.n == y.n && o.n == z.n && o.n == 1253567798);

    const int left[] = {1082, 625, 570, 2048};
    const int bridge[] = {17, 131, 27, 495};
    auto property = [&](int code) {
        auto id = predicate.find("http://www.wikidata.org/prop/direct/P" + to_string(code));
        assert(id);
        return id;
    };
    vector<int> side(predicate.n + 1), link(predicate.n + 1);
    for (int i = 0; i < 4; ++i) {
        side[property(left[i])] = i + 1;
        link[property(bridge[i])] = i + 1;
    }
    uint64_t j = 0, subjects = 0;
    array<bool,4> seen{};
    array<vector<uint32_t>,4> targets;
    array<array<uint64_t,4>,4> visits{};
    // A bit per (A,B) within the two 2x2 panels per object ordinal.
    vector<uint8_t> matches(shared.n + object.n + 1);
    assert(matches.size() <= UINT32_MAX);
    array<array<uint64_t,4>,4> distinct{};
    for (uint64_t i = 0; i < p.n; ++i) {
        auto pred = p.get(i);
        if (side[pred]) seen[side[pred] - 1] = true;
        do {
            if (link[pred]) targets[link[pred] - 1].push_back(o.get(j));
        } while (!z.get(j++));
        if (!y.get(i)) continue;
        ++subjects;
        for (int a = 0; a < 4; ++a) {
            if (!seen[a]) continue;
            for (int b = 2 * (a / 2); b < 2 * (a / 2) + 2; ++b) {
                const uint8_t mask = 1u << (2 * a + b % 2);
                visits[a][b] += targets[b].size();
                for (auto target : targets[b]) {
                    if (!(matches.at(target) & mask)) {
                        ++distinct[a][b];
                        matches[target] |= mask;
                    }
                }
            }
        }
        seen.fill(false);
        for (auto &v : targets) v.clear();
    }
    assert(j == o.n && subjects == shared.n + subject.n);
    cout << "a\tb\treverse_probes\tdistinct_keys\n";
    for (int a = 0; a < 4; ++a)
        for (int b = 2 * (a / 2); b < 2 * (a / 2) + 2; ++b)
            cout << left[a] << '\t' << bridge[b] << '\t' << visits[a][b] << '\t' << distinct[a][b] << '\n';
}
