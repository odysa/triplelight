#include <chrono>
#include <numeric>
#include "hdt.hpp"
#include <array>
#ifdef NDEBUG
#error Assertions required
#endif

// A reverse driver visits one bridge posting for each subject having
// any A value. Its cache sees every B object once per incident subject,
// even if that object cannot pass a type guard.
int main(int argc, char **argv) {
    assert(argc == 3);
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

    assert(o.n<=UINT32_MAX && predicate.n>=256 && predicate.n<=UINT32_MAX);
    const auto start=chrono::steady_clock::now();
    vector<uint32_t> frequency(predicate.n+1);
    for(uint64_t i=0;i<p.n;++i) ++frequency.at(p.get(i));
    vector<uint32_t> rank(predicate.n);
    iota(rank.begin(),rank.end(),1);
    constexpr uint32_t K=256;
    partial_sort(rank.begin(),rank.begin()+K,rank.end(),[&](uint32_t a,uint32_t b){
        return frequency[a]!=frequency[b] ? frequency[a]>frequency[b] : a<b;
    });
    vector<uint32_t> slot(predicate.n+1,K);
    for(uint32_t i=0;i<K;++i)slot[rank[i]]=i;
    const auto ranked=chrono::steady_clock::now();
    vector<uint32_t> cells(K*K);
    struct Item {uint32_t index,degree;};
    array<Item,K> row;
    uint32_t n=0;
    uint64_t edge=0,subjects=0,updates=0,degreeSum=0;
    const bool build=string(argv[2])=="matrix";
    for(uint64_t i=0;i<p.n;++i){
        auto col=slot.at(p.get(i));
        auto begin=edge;
        while(!z.get(edge++)) {}
        if(col<K){
            assert(n<K);
            row[n++]={col,uint32_t(edge-begin)};
            degreeSum+=edge-begin;
        }
        if(!y.get(i))continue;
        if(build){
            for(uint32_t a=0;a<n;++a){
                auto target=cells.data()+K*row[a].index;
                for(uint32_t b=0;b<n;++b)target[row[b].index]+=row[b].degree;
            }
        }
        updates+=n*n;
        ++subjects;
        n=0;
    }
    assert(!n && subjects==shared.n+subject.n && edge==o.n);
    const auto done=chrono::steady_clock::now();
    cerr<<argv[2]<<" rank_s="<<chrono::duration<double>(ranked-start).count()
        <<" sweep_s="<<chrono::duration<double>(done-ranked).count()
        <<" subjects="<<subjects<<" edges="<<degreeSum<<" opportunities="<<updates<<endl;
    if(!build) return 0;
    uint64_t diagonal=0;
    for(uint32_t a=0;a<K;++a){
        diagonal+=cells[a*K+a];
        for(uint32_t b=0;b<K;++b)assert(cells[a*K+b]<=cells[b*K+b]);
    }
    assert(diagonal==degreeSum);
    ofstream file("table.bin",ios::binary);
    file.write(reinterpret_cast<const char*>(rank.data()),K*sizeof(uint32_t));
    file.write(reinterpret_cast<const char*>(cells.data()),cells.size()*sizeof(uint32_t));
    file.close();
    assert(file);
    for(uint32_t a=0;a<K;++a)cout<<a<<'\t'<<predicate.decode(rank[a])<<'\t'<<frequency[rank[a]]<<'\n';
}
