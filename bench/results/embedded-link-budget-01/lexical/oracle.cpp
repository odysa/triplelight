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
    auto country=shared.find("http://www.wikidata.org/entity/Q6256");
    assert(country);
    auto instance=property(31),member=property(463),population=property(1082),location=property(17);
    vector<Id> members, values, places;
    unordered_map<Id,vector<Id>> groups;
    struct Input {Id subject, value, place;};
    vector<Input> input;
    bool selected=false;
    uint64_t sid=1,j=0;
    for(uint64_t i=0;i<p.n;++i) {
        auto pred=p.get(i);
        do {
            if(pred==instance) selected|=o.get(j)==country;
            if(pred==member) members.push_back(o.get(j));
            if(pred==population) values.push_back(o.get(j));
            if(pred==location && o.get(j)<=shared.n) places.push_back(o.get(j));
        } while(!z.get(j++));
        if(!y.get(i)) continue;
        if(selected && sid<=shared.n && !members.empty()) groups.emplace(sid,members);
        for(Id value:values) for(Id place:places) input.push_back({Id(sid),value,place});
        members.clear();
        values.clear();
        places.clear();
        selected=false;
        ++sid;
    }
    assert(j==o.n && sid==shared.n+subject.n+1);
    unordered_map<Id,string> subjects,objects;
    ofstream ref("168.ref",ios::binary);
    uint64_t rows=0;
    for(auto [s,v,c]:input) {
        auto it=groups.find(c);
        if(it==groups.end()) continue;
        if(!subjects.contains(s))subjects[s]=s<=shared.n?shared.decode(s):subject.decode(s-shared.n);
        auto remember=[&](Id id) {
            if(!objects.contains(id))objects[id]=id<=shared.n?shared.decode(id):object.decode(id-shared.n);
        };
        remember(v);
        remember(c);
        for(Id m:it->second) {
            remember(m);
            Id row[4]={s,v,c,m};
            ref.write(reinterpret_cast<char*>(row),sizeof row);
            ++rows;
        }
    }
    ref.close();
    assert(ref && rows==16893224);
    for(auto [name,dict]:{pair{"subjects",&subjects},pair{"objects",&objects}}){
        ofstream out(name);
        for(const auto &[id,s]:*dict) out<<id<<'\t'<<s<<'\n';
        out.close();
        assert(out);
    }
    cout<<"rows "<<rows<<" subjects "<<subjects.size()<<" objects "<<objects.size()<<endl;
}
