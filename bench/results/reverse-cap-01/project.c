// Only for the pinned little-endian HDT source in README.md.
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

static const uint64_t rows = 1253567798;
static const uint64_t pairs = 825288511;
static const size_t length = 13455782866ULL;

static uint64_t field(const uint8_t *data, uint64_t index, unsigned width) {
    uint64_t bit = index * width, word = 0;
    memcpy(&word, data + bit / 8, (bit % 8 + width + 7) / 8);
    return (word >> (bit % 8)) & ((1ULL << width) - 1);
}

static int increasing(const uint64_t *a, const uint64_t *b) {
    for (int i = 0; i < 3; ++i)
        if (a[i] != b[i]) return a[i] < b[i];
    return 0;
}

static int project(const uint8_t *data, FILE *big, FILE *small) {
    const uint8_t *end_subject = data + 6894095675ULL;
    const uint8_t *end_pair = data + 6997256750ULL;
    const uint8_t *predicates = data + 7153952737ULL;
    const uint8_t *objects = data + 8598207644ULL;
    uint64_t s = 1, j = 0, a = rows / 2, b = rows / 2, previous[3] = {0};
    for (uint64_t i = 0; i < rows; ++i) {
        if (j >= pairs || s > 92498623) return 1;
        a += 100000000;
        b += 1000000;
        if (a >= rows || b >= rows) {
            uint64_t p = field(predicates, j, 14);
            uint64_t o = field(objects, i, 31);
            if (!p || p > 8604 || !o || o > 33580954 + 272296662) return 1;
            uint64_t triple[] = {s, p + 92498623, o <= 33580954 ? o : o + 58917669 + 8604};
            if (!increasing(previous, triple)) return 1;
            memcpy(previous, triple, sizeof(triple));
            if (a >= rows) {
                a -= rows;
                if (fwrite(triple, sizeof(triple), 1, big) != 1) return 1;
            }
            if (b >= rows) {
                b -= rows;
                if (fwrite(triple, sizeof(triple), 1, small) != 1) return 1;
            }
        }
        if (field(end_pair, i, 1)) {
            s += field(end_subject, j, 1);
            ++j;
        }
    }
    return s != 92498624 || j != pairs || a != rows / 2 || b != rows / 2;
}

int main(int argc, char **argv) {
    uint16_t endian = 1;
    if (argc != 2 || *(uint8_t *)&endian != 1) return 1;
    int fd = open(argv[1], O_RDONLY);
    if (fd < 0 || lseek(fd, 0, SEEK_END) != (off_t)length) return 1;
    const uint8_t *data = mmap(NULL, length, PROT_READ, MAP_PRIVATE, fd, 0);
    close(fd);
    if (data == MAP_FAILED) return 1;
    FILE *big = fopen("100m.bin", "wbx");
    if (!big) return 1;
    FILE *small = fopen("1m.bin", "wbx");
    if (!small) {
        fclose(big);
        return 1;
    }
    int status = project(data, big, small);
    if (fclose(big)) status = 1;
    if (fclose(small)) status = 1;
    return status;
}
