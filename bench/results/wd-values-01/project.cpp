// For the authenticated WDBench HDT only, little-endian hosts.
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <stdexcept>
#include <string>
#include <sys/mman.h>
#include <unistd.h>
#include <vector>

using Byte = unsigned char;
constexpr size_t size = 13455782866ULL;
constexpr unsigned shared = 33580954, objects = 272296662, predicates = 8604;
static void require(bool ok) {
    if (!ok) throw std::runtime_error("unexpected pinned HDT layout");
}

template<class Emit>
void words(const Byte *ptr, size_t extent, unsigned count, Emit emit) {
    const auto end = ptr + extent;
    std::string word;
    for (unsigned i = 1; i <= count; ++i) {
        unsigned keep = 0;
        if ((i - 1) % 16) {
            for (unsigned shift = 0;; shift += 7) {
                require(ptr < end && shift <= 21);
                unsigned b = *ptr++;
                keep |= (b & 127) << shift;
                if (b & 128) break;
            }
        }
        require(keep <= word.size());
        auto zero = static_cast<const Byte*>(memchr(ptr, 0, end - ptr));
        require(zero != nullptr);
        word.resize(keep);
        word.append(reinterpret_cast<const char*>(ptr), zero - ptr);
        emit(i, word);
        ptr = zero + 1;
    }
    require(ptr == end);
}

template<unsigned width>
unsigned field(const Byte *data, size_t i) {
    const auto bit = i * width;
    uint64_t n = 0;
    memcpy(&n, data + bit / 8, (width + 14) / 8);
    return (n >> (bit % 8)) & ((1ULL << width) - 1);
}

int main(int argc, char **argv) {
    uint16_t endian = 1;
    require(argc == 2 && *reinterpret_cast<Byte*>(&endian) == 1);
    int fd = open(argv[1], O_RDONLY);
    require(fd >= 0 && lseek(fd, 0, SEEK_END) == size);
    auto data = static_cast<const Byte*>(mmap(nullptr, size, PROT_READ, MAP_PRIVATE, fd, 0));
    close(fd);
    require(data != MAP_FAILED);
    std::vector<std::string> names(predicates + 1);
    words(data + 526912537, 46983, predicates, [&](unsigned i, const auto &s){names[i] = s;});
    std::vector<Byte> kind(shared + objects + 1);
    std::vector<unsigned> index(kind.size());
    std::vector<std::string> lexical;
    unsigned distinct[3] = {};
    words(data + 597161038, 6296934570ULL, objects, [&](unsigned i, const std::string &s) {
        if (s[0] != '"') return;
        auto k = s.ends_with("\"^^<http://www.w3.org/2001/XMLSchema#decimal>") ? 1 :
                 s.ends_with("\"^^<http://www.w3.org/2001/XMLSchema#integer>") ? 2 : 0;
        if (k == 1) {
            index[i + shared] = lexical.size();
            lexical.push_back(s.substr(1, s.size() - sizeof("\"^^<http://www.w3.org/2001/XMLSchema#decimal>")));
        }
        ++distinct[k];
        kind[i + shared] = k;
    });
    fprintf(stderr, "decimal=%u integer=%u\n", distinct[1], distinct[2]);
    FILE *sample = fopen("samples.tsv", "wx");
    require(sample);
    std::vector<unsigned> frequency(lexical.size());
    unsigned counts[predicates+1][3] = {};
    unsigned pair = 0, subject = 1;
    for (size_t i = 0; i < 1253567798; ++i) {
        require(pair < 825288511);
        unsigned p = field<14>(data + 7153952737ULL, pair);
        unsigned o = field<31>(data + 8598207644ULL, i);
        require(p && p <= predicates && o && o < kind.size());
        if ((p == 200 || p == 1128 || p == 5130 || p == 948 || p == 90 || p == 1138) &&
            kind[o] == 1 && counts[p][1] < 100000) {
            require(fprintf(sample,"%u\t%u\t%u\t%s\n",p,subject,o,lexical[index[o]].c_str()) > 0);
        }
        if (kind[o] == 1) ++frequency[index[o]];
        ++counts[p][kind[o]];
        if (field<1>(data + 6997256750ULL, i)) {
            subject += field<1>(data + 6894095675ULL, pair++);
        }
    }
    require(pair == 825288511 && subject == 92498624);
    for (unsigned p = 1; p <= predicates; ++p) {
        printf("%u\t%s\t%u\t%u\t%u\n",p,names[p].c_str(),counts[p][0],counts[p][1],counts[p][2]);
    }
    require(fclose(sample)==0);
    FILE *out = fopen("decimal.tsv", "wx");
    require(out);
    for (size_t i=0; i<frequency.size(); ++i) {
        require(frequency[i] && lexical[i].find_first_of("\n\r\t")==std::string::npos);
        require(fprintf(out,"%u\t%s\n",frequency[i],lexical[i].c_str())>0);
    }
    require(fclose(out)==0);
    return fflush(stdout) != 0;
}
