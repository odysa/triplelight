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
    using Id=uint32_t;
    string property;
    assert(cin>>property);
    auto target=predicate.find(property);
    assert(target);
    auto term=[&](Id id,const Dict& local) {
        string s=id<=shared.n ? shared.decode(id):local.decode(id-shared.n);
        if(s.starts_with("_:") || s.starts_with("\"")) return s;
        return "<"+s+">";
    };
    uint64_t j=0,rows=0;
    Id sid=1;
    for(uint64_t i=0;i<p.n;++i){
        bool match=p.get(i)==target;
        do {
            if(match){
                cout<<term(sid,subject)<<'\t'<<term(o.get(j),object)<<'\n';
                ++rows;
            }
        } while(!z.get(j++));
        if(y.get(i)) ++sid;
    }
    assert(sid==shared.n+subject.n+1 && j==o.n && rows==2682328);
}
