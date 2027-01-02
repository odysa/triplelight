#include <array>
#include "hdt.hpp"
int main(int argc,char**argv){
    assert(argc==2);
    int fd=open(argv[1],O_RDONLY);
    auto size=lseek(fd,0,SEEK_END);
    auto base=static_cast<Byte>(mmap(nullptr,size,PROT_READ,MAP_PRIVATE,fd,0));
    assert(base!=MAP_FAILED);
    Byte pos=base;
    control(pos,1);auto h=control(pos,2);assert(h=="length=1683;");pos+=1683;
    control(pos,3);
    Dict shared(pos),subject(pos),predicate(pos),object(pos);
    assert(control(pos,4).find("order=1;")!=string::npos);
    Packed y(pos,true),z(pos,true),p(pos),o(pos);
    assert(pos==base+size&&p.n==y.n&&o.n==z.n&&o.n==1253567798);
    auto property=[&](int code) {
        auto id=predicate.find("http://www.wikidata.org/prop/direct/P"+to_string(code));
        assert(id);
        return id;
    };
#ifdef NDEBUG
#error Assertions required
#endif
    using Id = uint32_t;
    assert(shared.n+subject.n<UINT32_MAX && shared.n+object.n<UINT32_MAX);
    const int A[]={1082,625},B[]={17,131},T[]={6256,35657},R[]={36,150,463};
    const uint64_t pa[]={property(A[0]),property(A[1])};
    const uint64_t pb[]={property(B[0]),property(B[1])};
    const uint64_t pr[]={property(R[0]),property(R[1]),property(R[2])};
    const auto instance=property(31);
    auto type=[&](int n) {
        auto iri="http://www.wikidata.org/entity/Q"+to_string(n);
        auto q=shared.find(iri);
        if(q)return uint64_t(q);
        auto other=object.find(iri);
        assert(other);
        return uint64_t(shared.n+other);
    };
    const uint64_t pt[]={type(T[0]),type(T[1])};
    struct Fan { uint64_t incoming=0, joined[2]={}; };
    struct Guard { bool matches[2]={}; uint64_t degree[3]={}; };
    unordered_map<Id,Fan> fan[2];
    unordered_map<Id,Guard> guards;
    uint64_t totalsA[2]={},totalsB[2]={},totalsT[2]={},widths[2]={};
    vector<Id> links[2];
    Guard current;
    uint64_t sid=1,j=0;
    for(uint64_t i=0;i<p.n;++i){
        auto pred=p.get(i);
        do {
            if(pred==instance)for(int t=0;t<2;++t)current.matches[t]|=o.get(j)==pt[t];
            for(int r=0;r<3;++r)current.degree[r]+=pred==pr[r];
            for(int a=0;a<2;++a)widths[a]+=pred==pa[a];
            for(int b=0;b<2;++b)if(pred==pb[b]){
                ++totalsB[b];
                if(o.get(j)<=shared.n)links[b].push_back(o.get(j));
            }
        }while(!z.get(j++));
        if(!y.get(i))continue;
        for(int t=0;t<2;++t)totalsT[t]+=current.matches[t];
        if(sid<=shared.n && (current.matches[0] || current.matches[1]))guards.emplace(sid,current);
        for(int b=0;b<2;++b){
            for(Id dst:links[b]){
                auto& f=fan[b][dst];
                ++f.incoming;
                for(int a=0;a<2;++a)f.joined[a]+=widths[a];
            }
            links[b].clear();
        }
        for(int a=0;a<2;++a){totalsA[a]+=widths[a];widths[a]=0;}
        current={};
        ++sid;
    }
    assert(j==o.n && sid==shared.n+subject.n+1);
    cout<<"key\tleft_edges\tbridge_edges\tguard_keys\tprobes\trows\n";
    auto emit=[&](string key,int a,int b,int t,int r){
        uint64_t probes=0;
        __uint128_t rows=0;
        for(auto& [id,g]:guards){
            if(!g.matches[t]||!g.degree[r]||!fan[b].contains(id))continue;
            auto& f=fan[b].at(id);
            probes+=f.incoming;
            rows+=__uint128_t(f.joined[a])*g.degree[r];
        }
        assert(rows<=UINT64_MAX);
        cout<<key<<'\t'<<totalsA[a]<<'\t'<<totalsB[b]<<'\t'<<totalsT[t]<<'\t'<<probes<<'\t'<<uint64_t(rows)<<'\n';
    };
    for(int a=0;a<2;++a)for(int b=0;b<2;++b)for(int t=0;t<2;++t)for(int r=0;r<2;++r)
        emit("grid/"+to_string(A[a])+"-"+to_string(B[b])+"-"+to_string(T[t])+"-"+to_string(R[r]),a,b,t,r);
    emit("multiple_bgps/168",0,0,0,2);
}
