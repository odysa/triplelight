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
    const auto subjects=shared.n+subject.n;
    assert(subjects+object.n<UINT32_MAX);

    ifstream ans(argv[2],ios::binary);
    assert(ans);Id id,prev=0;uint64_t sum;
    while(ans.read(reinterpret_cast<char*>(&id),4)){
        assert(id>prev&&id<=subjects);prev=id;
        ans.read(reinterpret_cast<char*>(&sum),8);assert(ans&&sum>0);
        string iri=id<=shared.n?shared.decode(id):subject.decode(id-shared.n);
        cout<<iri<<'\t'<<sum<<'\n';
    }
    assert(ans.eof()&&ans.gcount()==0);
}
