// Trusted, read-only HDT section projection. No HDT query index or native store.
#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>
#include <unistd.h>

using u32 = std::uint32_t;
using u64 = std::uint64_t;
constexpr u32 KEY = (1u << 28) - 1;
constexpr u32 CAP = 100000;

inline void require(bool condition) {
    if (!condition) throw std::runtime_error("invalid projection");
}

struct Region {
    u64 start, count;
    u32 bits;
};

struct Prefix {
    u64 start, length;
    u32 count, block;
};

inline void read_at(int fd, u64 start, char *dst, size_t n) {
    while (n > 0) {
        auto got = pread(fd, dst, n, static_cast<off_t>(start));
        require(got > 0);
        dst += got;
        n -= got;
        start += got;
    }
}

// Sequential PFC decoder. Only reconstruct enough bytes to exclude a new IRI
// from the full subject domain, including every non-shared subject.
inline void check_namespace(int fd, Prefix p, const std::string &reserved) {
    std::vector<char> buf(1u << 18);
    size_t at=0, size=0;
    auto refill = [&] {
        if (at < size) return;
        size=std::min<u64>(buf.size(), p.length);
        require(size != 0);
        read_at(fd, p.start, buf.data(), size);
        p.start += size;
        p.length -= size;
        at=0;
    };
    std::string prev;
    u64 previous_len=0;
    for (u32 k=0; k<p.count; ++k) {
        u64 length=0;
        if (k % p.block != 0) {
            for (unsigned shift=0;;shift+=7) {
                require(shift <= 56);
                refill();
                unsigned b=static_cast<unsigned char>(buf[at++]);
                length |= u64(b&127) << shift;
                if (b&128) break;
            }
        }
        require(length<=previous_len);
        prev.resize(std::min<u64>(length,reserved.size()));
        for (;;) {
            refill();
            auto end=static_cast<const char*>(std::memchr(buf.data()+at,0,size-at));
            size_t n=end ? static_cast<size_t>(end-buf.data()-at) : size-at;
            prev.append(buf.data()+at,std::min(n,reserved.size()-prev.size()));
            length+=n;
            at+=n;
            if (end) {++at;break;}
        }
        require(length && prev!=reserved && prev[0]!='"');
        previous_len=length;
    }
    require(p.length==0 && at==size);
}

struct Layout {
    int fd;
    u32 shared, subjects, predicates, objects;
    std::array<Region,4> region;
    std::array<u32,4> selected;
    std::vector<u32> replacements;
    std::vector<u32> colors;
    explicit Layout(std::istream &input) {
        u32 n;
        std::string reserved;
        require(bool(input >> fd >> shared >> subjects >> predicates >> objects >> n >> reserved));
        require(fd>=0 && shared>0 && shared<=KEY && shared<=subjects && shared<=objects &&
                predicates>0 && predicates<=65536 && n<=1024 && !reserved.empty() && reserved.size()<=128);
        for (u32 expected : {shared,subjects-shared}) {
            Prefix p{};
            require(bool(input>>p.start>>p.length>>p.count>>p.block));
            require(p.count==expected && p.block>0);
            check_namespace(fd,p,reserved);
        }
        replacements.resize(n);
        u32 last=shared;
        for (auto &v: replacements) {
            require(bool(input>>v) && v>last && v<=objects);
            last=v;
        }
        colors.assign(predicates+1,0);
        for (u32 i=0;i<4;++i) {
            auto &p=selected[i];
            require(bool(input>>p) && p && p<=predicates && !colors[p]);
            colors[p]=1u<<(i+28);
        }
        for (auto &r:region) {
            require(bool(input>>r.start>>r.count>>r.bits) && r.bits>0 && r.bits<=32 &&
                    r.count>0 && r.count<UINT32_MAX);
        }
        for (unsigned i=0;i<2;++i) {
            auto b=region[i],values=region[i+2];
            require(b.bits==1 && b.count>=values.count && b.count-values.count<64);
        }
        require((input>>std::ws).eof());
    }
};

// A fixed-size private buffer per logical tape, always reading whole byte
// blocks except for the last load. The 8-byte lookahead is zero padded.
class Tape {
    int fd;
    Region r;
    u64 left, mask;
    std::vector<char> data;
    u32 bit=0, end=0;
    void refill() {
        require(left>0);
        u32 n=static_cast<u32>(std::min<u64>(131072,left));
        u32 bytes=(n*r.bits+7)/8;
        read_at(fd,r.start,data.data(),bytes);
        std::memset(data.data()+bytes,0,8);
        bit=0; end=n*r.bits;
        r.start+=bytes; left-=n;
    }
public:
    Tape(int f, Region source) : fd(f),r(source),left(r.count),mask((u64(1)<<r.bits)-1),
        data(16384u*r.bits+8) {}
    u32 take() {
        if(bit==end)refill();
        u64 word;
        std::memcpy(&word,data.data()+(bit>>3),8);
        auto answer=static_cast<u32>((word>>(bit&7))&mask);
        bit+=r.bits;
        return answer;
    }
    void end_map() {
        while (left || bit<end)require(take()==0);
        if (bit&7) require((static_cast<unsigned char>(data[bit>>3])>>(bit&7))==0);
    }
};

// Validate all SPO groups in the first pass. Projection passes need only
// the shared-subject prefix. Object-only and subject-only IDs never alias.
template<bool FULL,class Visit>
std::array<u64,4> scan(const Layout &g,Visit visit) {
    Tape y(g.fd,g.region[0]),z(g.fd,g.region[1]),ps(g.fd,g.region[2]),os(g.fd,g.region[3]);
    std::array<u64,4> counts{};
    std::vector<u32> seen(g.replacements.size(),0);
    u32 lastp=0,s=1;
    u64 total=0;
    for (u64 i=0;i<g.region[2].count;++i) {
        if (!FULL && s>g.shared) break;
        u32 p=ps.take();
        require(s<=g.subjects && p>lastp && p<=g.predicates);
        lastp=p;
        auto tag=g.colors[p];
        u32 last=0;
        u64 begin=total;
        do {
            u32 o=os.take();
            require(o>last && o<=g.objects);
            ++total;
            last=o;
            if (FULL && !seen.empty() && o>=g.replacements[0]) {
                auto it=std::lower_bound(g.replacements.begin(),g.replacements.end(),o);
                if (it!=g.replacements.end() && *it==o) ++seen[it-g.replacements.begin()];
            }
            if(tag && s<=g.shared && o<=g.shared) visit(s,o,tag);
        } while(!z.take());
        if(FULL && tag) counts[__builtin_ctz(tag)-28]+=total-begin;
        if(y.take()){++s;lastp=0;}
    }
    if(FULL) {
        require(total==g.region[3].count && s==g.subjects+1 && lastp==0);
        y.end_map();z.end_map();
        u64 touched=0;
        for(auto n:seen){require(n>0);touched+=n;}
        require(seen.empty() || touched==56);
    }
    return counts;
}

class Domain {
    std::vector<u64> bits;
    std::vector<u32> prefix;
public:
    explicit Domain(u32 n) : bits(n/64+1),prefix(bits.size()+1) {}
    void add(u32 id) {bits[id/64]|=u64(1)<<(id&63);}
    void freeze(){
        for(size_t i=0;i<bits.size();++i)prefix[i+1]=prefix[i]+__builtin_popcountll(bits[i]);
    }
    u32 size() const {return prefix.back();}
    bool has(u32 id) const {return bits[id/64]&(u64(1)<<(id&63));}
    u32 rank(u32 id) const {
        return prefix[id/64]+__builtin_popcountll(bits[id/64]&((u64(1)<<(id&63))-1));
    }
};

struct Edges {
    std::vector<u32> offset, row;
    explicit Edges(u32 n): offset(n+1) {}
    u32 prepare(){
        for(size_t i=1;i<offset.size();++i){
            require(offset[i]<=UINT32_MAX-offset[i-1]);
            offset[i]+=offset[i-1];
        }
        return offset.back();
    }
};

struct Graph {
    Edges forward, reverse;
    explicit Graph(u32 n): forward(n),reverse(n){}
    u32 size()const{return static_cast<u32>(forward.offset.size()-1);}
    void project(const Layout &g,const Domain &d) {
        scan<false>(g,[&](u32 s,u32 o,u32) {
            if (!d.has(s))return;
            require(d.has(o));
            ++forward.offset[d.rank(s)+1];
            ++reverse.offset[d.rank(o)+1];
        });
        const u32 m=forward.prepare();
        require(reverse.prepare()==m);
        // Core live arrays at construction, postorder and label checking.
        require(24ull*size()+8ull*m+(16ull<<20)<=(1856ull<<20));
        forward.row.resize(m); reverse.row.resize(m);
        auto a=forward.offset,b=reverse.offset;
        scan<false>(g,[&](u32 s,u32 o,u32 tag) {
            if(!d.has(s))return;
            require(d.has(o));
            u32 x=d.rank(s),y=d.rank(o);
            require(a[x]<forward.offset[x+1] && b[y]<reverse.offset[y+1]);
            forward.row[a[x]++]=y|tag;
            reverse.row[b[y]++]=x|tag;
        });
        for(u32 i=0;i<size();++i)require(a[i]==forward.offset[i+1] && b[i]==reverse.offset[i+1]);
    }
};
