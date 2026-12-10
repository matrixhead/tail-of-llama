// Chunker: content-defined (gear) or fixed-size chunk boundaries.
// Usage: chunker cdc <file> <start> <length> <min> <avg_log2> <max> <out>
//        chunker fixed <file> <start> <length> <block> <out>
// Emits uint32 little-endian chunk lengths to <out>.
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>

static uint64_t gear[256];

static uint64_t splitmix64(uint64_t *s) {
    uint64_t z = (*s += 0x9e3779b97f4a7c15ULL);
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
    z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
    return z ^ (z >> 31);
}

static void init_gear(void) {
    uint64_t seed = 0x243f6a8885a308d3ULL; // fixed, reproducible
    for (int i = 0; i < 256; i++) gear[i] = splitmix64(&seed);
}

static void put32(FILE *f, uint32_t v) {
    unsigned char b[4] = {v & 255, (v >> 8) & 255, (v >> 16) & 255, (v >> 24) & 255};
    fwrite(b, 1, 4, f);
}

int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "bad args\n"); return 2; }
    const char *mode = argv[1];
    const char *path = argv[2];
    int fd = open(path, O_RDONLY);
    if (fd < 0) { perror("open"); return 2; }
    struct stat st;
    if (fstat(fd, &st) != 0) { perror("fstat"); return 2; }
    size_t fsz = (size_t)st.st_size;
    unsigned char *map = mmap(NULL, fsz, PROT_READ, MAP_PRIVATE, fd, 0);
    if (map == MAP_FAILED) { perror("mmap"); return 2; }

    size_t start = 0, len = fsz;
    uint32_t min = 0, max = 0, block = 0;
    int avglog = 12;
    const char *outpath = NULL;

    if (strcmp(mode, "cdc") == 0) {
        if (argc != 9) { fprintf(stderr, "cdc args\n"); return 2; }
        start = strtoull(argv[3], NULL, 10);
        len = strtoull(argv[4], NULL, 10);
        min = (uint32_t)strtoul(argv[5], NULL, 10);
        avglog = atoi(argv[6]);
        max = (uint32_t)strtoul(argv[7], NULL, 10);
        outpath = argv[8];
    } else if (strcmp(mode, "fixed") == 0) {
        if (argc != 7) { fprintf(stderr, "fixed args\n"); return 2; }
        start = strtoull(argv[3], NULL, 10);
        len = strtoull(argv[4], NULL, 10);
        block = (uint32_t)strtoul(argv[5], NULL, 10);
        outpath = argv[6];
    } else { fprintf(stderr, "bad mode\n"); return 2; }

    if (start > fsz || len > fsz - start) { fprintf(stderr, "range out of file\n"); return 2; }
    FILE *out = fopen(outpath, "wb");
    if (!out) { perror("fopen"); return 2; }
    init_gear();

    const unsigned char *p = map + start;
    if (strcmp(mode, "fixed") == 0) {
        size_t off = 0;
        while (off < len) {
            size_t n = len - off;
            if (n > block) n = block;
            put32(out, (uint32_t)n);
            off += n;
        }
    } else {
        uint64_t mask = (avglog >= 64) ? ~0ULL : ((1ULL << avglog) - 1);
        size_t pos = 0;
        while (pos < len) {
            size_t remain = len - pos;
            size_t cap = remain < max ? remain : max;
            uint64_t h = 0;
            size_t n = 0;
            // Always consume at least min bytes, unless the tail is shorter.
            size_t floor = cap < min ? cap : min;
            while (n < floor) {
                h = (h << 1) + gear[p[pos + n]];
                n++;
            }
            while (n < cap) {
                h = (h << 1) + gear[p[pos + n]];
                n++;
                if ((h & mask) == 0) break;
            }
            put32(out, (uint32_t)n);
            pos += n;
        }
    }
    fclose(out);
    munmap(map, fsz);
    close(fd);
    return 0;
}
