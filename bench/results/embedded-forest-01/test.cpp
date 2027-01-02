#include "count.hpp"

// Exhaust all pairs of binary relations on a two-term universe.
// Choose ids across a page boundary and include loops.
Relation make_edges(int mask) {
    Relation r;
    for (Id x : {1,4096})
        for (Id y : {1,4096}) {
            if (mask&1) r.emplace_back(x,y);
            mask>>=1;
        }
    return r;
}

void check(const Relation &p, const Relation &q) {
    auto has=[](const Relation &r, Id x, Id y){
        return count(r.begin(),r.end(),pair{x,y})!=0;
    };
    Count chain=0, star=0, disconnected=0, reciprocal=0;
    for (Id x : {1,4096})
        for (Id y : {1,4096}) {
            reciprocal+=has(p,x,y)&&has(p,y,x);
            disconnected+=has(p,1,x)&&has(q,y,4096);
            for (Id z : {1,4096}) {
                star+=has(p,x,y)&&has(p,x,z);
                for (Id w : {1,4096})
                    chain+=has(p,x,y)&&has(q,z,y)&&has(p,z,w)&&has(q,w,1);
            }
        }
    auto verify=[](size_t atoms,size_t parts, map<string,vector<Arm>> graph, Count expected){
        Query query{};
        query.atoms=atoms;
        query.width=graph.size();
        query.pages=2;
        query.components=parts;
        query.graph=graph;
        assert(query.count()==expected);
        return query.centers;
    };
    verify(4,1,{{"x",{{&p,false,"y",0}}},
                {"y",{{&p,true,"x",0},{&q,true,"z",0}}},
                {"z",{{&q,false,"y",0},{&p,false,"w",0}}},
                {"w",{{&p,true,"z",0},{&q,false,"",1}}}},chain);
    auto centers=verify(2,1,{{"x",{{&p,false,"y",0},{&p,false,"z",0}}},
                {"y",{{&p,true,"x",0}}},{"z",{{&p,true,"x",0}}}},star);
    Count distinct=0;
    for (Id x : {1,4096}) distinct+=has(p,x,1)||has(p,x,4096);
    assert(centers==distinct);
    verify(2,2,{{"x",{{&p,true,"",1}}},{"y",{{&q,false,"",4096}}}},disconnected);
    verify(2,1,{{"x",{{&p,false,"y",0},{&p,true,"y",0}}},
                {"y",{{&p,true,"x",0},{&p,false,"x",0}}}},reciprocal);
}

int main() {
    for (int p=0;p<16;p++)
        for (int q=0;q<16;q++) check(make_edges(p),make_edges(q));
}
