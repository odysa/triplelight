// Independent cardinality check for two-center trees on one pinned SPO HDT.
#include <algorithm>
#include <cstdint>
#include <limits>
#include <cassert>
#include <cstring>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>
#include <unordered_map>
#include <sys/mman.h>
#include <fcntl.h>
#include <unistd.h>

using namespace std;
using Byte=const unsigned char*;
static uint64_t var(Byte &p) {
    uint64_t value=0;
    for(int i=0;i<64;i+=7){
        unsigned b=*p++;
        value|=uint64_t(b&127)<<i;
        if(b&128)return value;
    }
    abort();
}
static string str(Byte &p) {
    string v(reinterpret_cast<const char*>(p)); p+=v.size()+1;return v;
}
static string control(Byte &p,int kind) {
    assert(!memcmp(p,"$HDT",4)&&p[4]==kind);
    p+=5;str(p);auto prop=str(p);p+=2;return prop;
}
struct Packed {
    int w; uint64_t n; Byte data;
    Packed(Byte &p,bool bits=false) {
        assert(*p==1); ++p;
        w=bits?1:*p++; assert(w>0&&w<=56);
        n=var(p);++p;data=p;p+=(n*w+7)/8+4;
    }
    uint64_t get(uint64_t i)const {
        assert(i<n);
        auto bit=i*w,offset=bit/8;
        uint64_t x=0;
        memcpy(&x,data+offset,min<uint64_t>(8,(n*w+7)/8-offset));
        return (x>>(bit%8))&((uint64_t(1)<<w)-1);
    }
};
struct Dict {
    uint64_t n,len,step;Packed offsets;Byte data;
    static uint64_t count(Byte &p){assert(*p==2);++p;return var(p);}
    Dict(Byte &p):n(count(p)),len(var(p)),step(var(p)),offsets(++p),data(p){
        assert(offsets.get(offsets.n-1)==len);p+=len+4;
    }
    string decode(uint64_t id)const {
        assert(id&&id<=n);--id;
        Byte pos=data+offsets.get(id/step);
        auto name=str(pos);
        for(uint64_t j=0;j<id%step;++j){
            auto prefix=var(pos);assert(prefix<=name.size());
            name.resize(prefix);name+=str(pos);
        }
        return name;
    }
    uint64_t find(const string& s)const {
        uint64_t lo=1,hi=n+1;
        while(lo<hi){
            auto mid=(lo+hi)/2;
            if(decode(mid)<s)lo=mid+1;else hi=mid;
        }
        return lo<=n && decode(lo)==s ? lo:0;
    }
};
