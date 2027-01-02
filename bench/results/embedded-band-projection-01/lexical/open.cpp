#include "hdt.hpp"
int main(int argc,char**argv){
    assert(argc==3);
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
        if(s.starts_with("_:")) return s;
        // HDT stores the raw body of plain literals on this corpus.
        // Do not treat embedded quotes as lexical delimiters.
        if(s.starts_with("\"")){
            assert(s.size()>=2 && s.back()=='"');
            string out="\"";
            for(size_t i=1;i+1<s.size();++i){
                char c=s[i];
                assert(static_cast<unsigned char>(c)>=32);
                if(c=='"' || c=='\\') out+='\\';
                out+=c;
            }
            return out+'"';
        }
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
    assert(sid==shared.n+subject.n+1 && j==o.n && rows==stoull(argv[2]));
}
