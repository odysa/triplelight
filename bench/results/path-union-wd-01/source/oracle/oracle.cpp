// Independent two-pass transpose SCC oracle on a predicate projection.
// Source order and the native execution planner have no role in reachability.
#include "projection.hpp"

using Ids = std::vector<u32>;
using Flags = std::vector<unsigned char>;

static Ids finish_order(const Edges &edges,u32 mask,u32 n){
    struct Frame{u32 id,next;};
    Flags seen(n);
    Ids post;
    post.reserve(n);
    std::vector<Frame> frames;
    frames.reserve(n);
    auto enter=[&](u32 v){
        seen[v]=1;
        frames.push_back({v,edges.offset[v]});
    };
    for(u32 v=0;v<n;++v){
        if(seen[v])continue;
        enter(v);
        while(!frames.empty()){
            auto &top=frames.back();
            if(top.next==edges.offset[top.id+1]){
                post.push_back(top.id);
                frames.pop_back();
            }else{
                u32 t=edges.row[top.next++];
                if((t&mask) && !seen[t&KEY])enter(t&KEY);
            }
        }
    }
    require(post.size()==n);
    return post;
}

static Ids partition(const Graph &g,u32 mask){
    const auto post=finish_order(g.forward,mask,g.size());
    const auto &e=g.reverse;
    Ids stack;
    stack.reserve(g.size());
    Ids name(g.size(),UINT32_MAX);
    u32 id=0;
    for(auto it=post.rbegin();it!=post.rend();++it){
        if(name[*it]!=UINT32_MAX)continue;
        name[*it]=id;
        stack.push_back(*it);
        while(!stack.empty()){
            u32 x=stack.back();
            stack.pop_back();
            for(u32 i=e.offset[x];i<e.offset[x+1];++i){
                u32 t=e.row[i],y=t&KEY;
                if((t&mask) && name[y]==UINT32_MAX){
                    name[y]=id;
                    stack.push_back(y);
                }
            }
        }
        ++id;
    }
    return name;
}

// Recheck each declared block by restricted breadth-first search in both
// directions. No DFS discovery order or low-link value is trusted here.
static u32 certify(const Edges &e,u32 mask,const Ids &name){
    u32 n=static_cast<u32>(name.size()),blocks=0;
    Flags seen(n),used(n);
    Ids queue;
    queue.reserve(n);
    for(u32 root=0;root<n;++root){
        if(seen[root])continue;
        auto block=name[root];
        require(block<n && !used[block]);
        used[block]=1;
        ++blocks;
        seen[root]=1;
        queue.clear();
        queue.push_back(root);
        for(size_t j=0;j<queue.size();++j){
            u32 x=queue[j];
            for(u32 i=e.offset[x];i<e.offset[x+1];++i){
                u32 t=e.row[i],y=t&KEY;
                if((t&mask) && name[y]==block && !seen[y]){
                    seen[y]=1;
                    queue.push_back(y);
                }
            }
        }
    }
    return blocks;
}

struct Answer{
    Flags positive;
    u32 blocks=0,loops=0,count=0,active_edges=0;
};

static Answer diagonal(const Graph &g,u32 mask){
    const auto name=partition(g,mask);
    Answer r;
    r.blocks=certify(g.forward,mask,name);
    require(r.blocks==certify(g.reverse,mask,name));
    r.positive.assign(g.size(),0);
    for(u32 x=0;x<g.size();++x){
        bool loop=false;
        for(u32 i=g.forward.offset[x];i<g.forward.offset[x+1];++i){
            u32 t=g.forward.row[i],y=t&KEY;
            if(!(t&mask))continue;
            ++r.active_edges;
            // Cross-block edges must strictly increase the block number.
            // Within a strongly connected block every edge has a return.
            require(name[x]<=name[y]);
            if(name[x]==name[y])r.positive[x]=1;
            loop |= x==y;
        }
        r.loops+=loop;
        r.count+=r.positive[x];
    }
    return r;
}

#ifndef ORACLE_TEST
int main(){
    try {
        const u32 one=1;
        require(*reinterpret_cast<const unsigned char*>(&one)==1 && sizeof(off_t)>=8);
        Layout layout(std::cin);
        Domain domain(layout.shared);
        std::cerr<<"scan\n";
        auto counts=scan<true>(layout,[&](u32,u32 o,u32){domain.add(o);});
        domain.freeze();
        Graph graph(domain.size());
        std::cerr<<"project\n";
        graph.project(layout,domain);
        std::cout<<"H "<<domain.size()<<" "<<graph.forward.row.size();
        for(auto n:counts)std::cout<<" "<<n;
        std::cout<<"\n";
        std::cerr<<"check\n";
        // Three singleton controls before the target. Parallel and overlapping
        // edges can alter work but never multiply a closure result.
        for(u32 role : {2u,4u,8u,3u}){
            auto r=diagonal(graph,role<<28);
            std::cout<<"A "<<role<<" "<<r.active_edges<<" "<<r.blocks<<" "
                     <<r.loops<<" "<<r.count<<"\n";
            if(r.count<=CAP && r.count){
                u32 written=0;
                for(u32 x=1;x<=layout.shared;++x){
                    if(domain.has(x) && r.positive[domain.rank(x)]){
                        std::cout<<x<<"\n";
                        ++written;
                    }
                }
                require(written==r.count);
            }
        }
        std::cout<<"END\n"<<std::flush;
        require(bool(std::cout));
        return 0;
    }catch(const std::exception&){
        std::cerr<<"invalid scan, resource refusal or failed certificate\n";
        return 2;
    }
}
#endif
