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
    auto property=[&](string code){
        auto id=predicate.find("http://www.wikidata.org/prop/direct/P"+code);
        assert(id);
        return id;
    };
    auto entity=[&](string code){
        auto id=shared.find("http://www.wikidata.org/entity/Q"+code);
        assert(id);
        return id;
    };
    auto instance=property("31"), image=property("18"), cast=property("161");
    auto duration=property("2047"), date=property("577"), occupation=property("106");
    auto position=property("39"), given=property("735");
    auto person=entity("5"), film=entity("11424"), politician=entity("82955");
    auto term=[&](Id id,const Dict& local){
        auto text=id<=shared.n ? shared.decode(id):local.decode(id-shared.n);
        if(text.starts_with("_:")) return text;
        assert(text.starts_with("http://"));
        return "<"+text+">";
    };
    uint64_t j=0, photos=0, movies=0, actors=0, politics=0;
    uint64_t images=0, durations=0, dates=0, positions=0, names=0;
    bool human=false, movie=false, eligible=false;
    vector<Id> people;
    Id sid=1;
    for(uint64_t i=0;i<p.n;++i){
        auto pred=p.get(i);
        do {
            if(pred==instance){
                auto id=o.get(j);
                human|=id==person;
                movie|=id==film;
            } else if(pred==occupation) eligible|=o.get(j)==politician;
            else if(pred==cast) people.push_back(o.get(j));
            else if(pred==image) ++images;
            else if(pred==duration) ++durations;
            else if(pred==date) ++dates;
            else if(pred==position) ++positions;
            else if(pred==given) ++names;
        } while(!z.get(j++));
        if(y.get(i)){
            if(human) photos+=images;
            if(eligible) politics+=positions*names;
            if(movie){
                movies+=people.size()*dates*durations;
                actors+=people.size();
                for(auto v:people)cout<<term(sid,subject)<<'\t'<<term(v,object)<<'\n';
            }
            images=durations=dates=positions=names=0;
            human=movie=eligible=false;
            people.clear();
            ++sid;
        }
    }
    assert(sid==shared.n+subject.n+1 && j==o.n);
    cerr<<"multiple_bgps/385 "<<photos<<"\nmultiple_bgps/282 "<<movies
        <<"\nmultiple_bgps/283 "<<actors<<"\nmultiple_bgps/122 "<<politics<<'\n';
}
