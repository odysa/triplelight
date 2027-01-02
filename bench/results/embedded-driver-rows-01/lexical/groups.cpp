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
    auto person=shared.find("http://www.wikidata.org/entity/Q5");
    assert(person);
    auto instance=property(31), country=property(27), birth=property(569), death=property(570);
    uint64_t subject_id=1,j=0,countries=0,births=0,deaths=0;
    bool human=false;
    ofstream square("512.ref"),single("513.ref"),dates("596.ref"),born("595.ref");
    for(uint64_t i=0;i<p.n;++i){
        auto pred=p.get(i);
        do {
            if(pred==instance) human|=o.get(j)==person;
            else if(pred==country) ++countries;
            else if(pred==birth) ++births;
            else if(pred==death) ++deaths;
        } while(!z.get(j++));
        if(!y.get(i)) continue;
        if(human && (countries || births)) {
            auto key=subject_id<=shared.n ? shared.decode(subject_id) : subject.decode(subject_id-shared.n);
            assert(key.starts_with("http://"));
            // All degrees are bounded by o.n, so pair products fit u64.
            if(countries) {
                square<<key<<'\t'<<countries*countries<<'\n';
                single<<key<<'\t'<<countries<<'\n';
            }
            if(births) born<<key<<'\t'<<births<<'\n';
            if(births && deaths) dates<<key<<'\t'<<births*deaths<<'\n';
        }
        human=false;
        countries=births=deaths=0;
        ++subject_id;
    }
    square.close();
    single.close();
    dates.close();
    born.close();
    assert(square && single && dates && born && j==o.n && subject_id==shared.n+subject.n+1);
}
