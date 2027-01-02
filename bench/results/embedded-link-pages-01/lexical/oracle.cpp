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
    auto entity=[&](int code){
        auto id=shared.find("http://www.wikidata.org/entity/Q"+to_string(code));
        assert(id);
        return id;
    };
    auto occupation=property(106), sex=property(21), instance=property(31),
         citizen=property(27), demonym=property(1549);
    auto player=entity(937857), male=entity(6581097), human=entity(5);
    using Id=uint32_t;
    struct Edge { Id person, country; bool male,human; };
    vector<Edge> edges;
    unordered_map<Id, vector<Id>> labels;
    vector<Id> countries;
    bool selected=false, is_male=false, is_human=false;
    uint64_t sid=1,j=0;
    assert(shared.n+subject.n<UINT32_MAX && shared.n+object.n<UINT32_MAX);
    for(uint64_t i=0;i<p.n;++i) {
        auto pred=p.get(i);
        do {
            if(pred==occupation) selected|=o.get(j)==player;
            if(pred==sex) is_male|=o.get(j)==male;
            if(pred==instance) is_human|=o.get(j)==human;
            if(pred==citizen && o.get(j)<=shared.n) countries.push_back(o.get(j));
            if(pred==demonym && sid<=shared.n) labels[sid].push_back(o.get(j));
        } while(!z.get(j++));
        if(!y.get(i)) continue;
        if(selected && (is_male || is_human)) {
            for(Id country:countries) edges.push_back({Id(sid),country,is_male,is_human});
        }
        countries.clear();
        selected=is_male=is_human=false;
        ++sid;
    }
    assert(j==o.n && sid==shared.n+subject.n+1);
    unordered_map<Id,string> people,places,words;
    for(auto q:{137,138}){
        auto name=to_string(q);
        ofstream ref(name+".ref",ios::binary);
        uint64_t rows=0;
        for(auto [person,country,m,h]:edges) {
            if(!(q==137?m:h)) continue;
            for(auto label:labels[country]){
                if(!people.contains(person))people[person]=person<=shared.n?shared.decode(person):subject.decode(person-shared.n);
                if(!places.contains(country))places[country]=shared.decode(country);
                if(!words.contains(label))words[label]=label<=shared.n?shared.decode(label):object.decode(label-shared.n);
                Id row[3]={person,country,label};
                ref.write(reinterpret_cast<char*>(row),sizeof row);
                ++rows;
            }
        }
        ref.close();
        assert(ref);
        cout<<name<<" "<<rows<<endl;
    }
    for(auto [name,dict]:{pair{"people",&people},pair{"places",&places},pair{"words",&words}}){
        ofstream out(name);
        for(const auto &[id,s]:*dict)out<<id<<'\t'<<s<<'\n';
        out.close();
        assert(out);
    }
}
