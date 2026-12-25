/* Voice lines from the game's own files: Wwise Vorbis (.wem) -> mono samples.
 *
 * Wwise stores Vorbis without its headers and with shortened packets. This rebuilds a normal Ogg
 * stream in memory and gives it to stb_vorbis. The format was worked out by Adam Gashlin (hcs) in
 * ww2ogg (BSD) and is kept up in vgmstream (ISC); codebooks.h comes from there.
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "codebooks.h"
#define STB_VORBIS_NO_STDIO
#define STB_VORBIS_NO_PUSHDATA_API
#define STB_VORBIS_NO_INTEGER_CONVERSION
#include "stb_vorbis.c"


/* ---------- bits, least significant first ---------- */
typedef struct { const uint8_t *p; uint32_t bits, at; } In;
typedef struct { uint8_t *p; uint32_t bits, at; } Out;     /* the buffer must be zeroed */

static uint32_t get(In *b, int n) {
    uint32_t v = 0; int k = 0;
    while (k < n) {
        if (b->at >= b->bits) return v;
        int o = b->at & 7, t = 8 - o; if (t > n - k) t = n - k;
        v |= (uint32_t)((b->p[b->at >> 3] >> o) & ((1u << t) - 1)) << k;
        k += t; b->at += t;
    }
    return v;
}
static void put(Out *b, int n, uint32_t v) {
    int k = 0;
    while (k < n && b->at < b->bits) {
        int o = b->at & 7, t = 8 - o; if (t > n - k) t = n - k;
        b->p[b->at >> 3] |= (uint8_t)(((v >> k) & ((1u << t) - 1)) << o);
        k += t; b->at += t;
    }
}
static uint32_t copy(Out *o, In *i, int n) { uint32_t v = get(i, n); put(o, n, v); return v; }
static int nbits(uint32_t v) { int r = 0; while (v) { r++; v >>= 1; } return r; }

static uint32_t quantvals(uint32_t entries, uint32_t dim) {
    if (!dim) return 0;
    uint32_t v = (uint32_t)floor(pow((double)entries, 1.0 / dim) + 1e-9);
    for (;;) {
        double a = pow((double)v, dim), b = pow((double)v + 1, dim);
        if (a <= entries + 0.5 && b > entries + 0.5) return v;
        if (a > entries) v--; else v++;
    }
}

static int codebook(Out *o, uint32_t id) {
    if (id >= CB_COUNT) return 0;
    In i = { CB_DATA + CB_OFF[id], (CB_OFF[id + 1] - CB_OFF[id]) * 8, 0 };
    put(o, 24, 0x564342);
    uint32_t dim = get(&i, 4), entries;
    put(o, 16, dim);
    entries = get(&i, 14);
    put(o, 24, entries);
    if (copy(o, &i, 1)) {                       /* ordered */
        copy(o, &i, 5);
        for (uint32_t e = 0; e < entries;) { uint32_t n = copy(o, &i, nbits(entries - e)); if (!n && i.at >= i.bits) return 0; e += n; }
    } else {
        int len = (int)get(&i, 3), sparse;
        sparse = (int)copy(o, &i, 1);
        if (!len || len > 5) return 0;
        for (uint32_t e = 0; e < entries; e++)
            if (!sparse || copy(o, &i, 1)) put(o, 5, get(&i, len));
    }
    uint32_t lookup = get(&i, 1);
    put(o, 4, lookup);
    if (lookup) {
        copy(o, &i, 32); copy(o, &i, 32);
        int vl = (int)copy(o, &i, 4) + 1;
        copy(o, &i, 1);
        for (uint32_t k = quantvals(entries, dim); k; k--) copy(o, &i, vl);
    }
    return 1;
}

typedef struct { int mode_bits; uint8_t flag[65]; int prev; } Modes;

static int setup(Out *o, In *i, int channels, Modes *md) {
    static const uint8_t head[7] = { 5, 'v', 'o', 'r', 'b', 'i', 's' };
    for (int k = 0; k < 7; k++) put(o, 8, head[k]);
    uint32_t books = copy(o, i, 8) + 1;
    for (uint32_t k = 0; k < books; k++) if (!codebook(o, get(i, 10))) return 0;
    put(o, 6, 0); put(o, 16, 0);
    uint32_t floors = copy(o, i, 6) + 1;
    for (uint32_t k = 0; k < floors; k++) {
        uint32_t cls[32], dims[16], parts, top = 0;
        put(o, 16, 1);
        parts = copy(o, i, 5);
        for (uint32_t j = 0; j < parts; j++) { cls[j] = copy(o, i, 4); if (cls[j] > top) top = cls[j]; }
        for (uint32_t j = 0; j <= top && parts; j++) {
            dims[j] = copy(o, i, 3) + 1;
            uint32_t sub = copy(o, i, 2);
            if (sub) copy(o, i, 8);
            for (uint32_t m = 0; m < (1u << sub); m++) copy(o, i, 8);
        }
        copy(o, i, 2);
        int range = (int)copy(o, i, 4);
        for (uint32_t j = 0; j < parts; j++) for (uint32_t m = 0; m < dims[cls[j]]; m++) copy(o, i, range);
    }
    uint32_t residues = copy(o, i, 6) + 1;
    for (uint32_t k = 0; k < residues; k++) {
        uint32_t cascade[64], n;
        put(o, 16, get(i, 2));
        copy(o, i, 24); copy(o, i, 24); copy(o, i, 24);
        n = copy(o, i, 6) + 1;
        copy(o, i, 8);
        for (uint32_t j = 0; j < n; j++) { uint32_t lo = copy(o, i, 3), hi = copy(o, i, 1) ? copy(o, i, 5) : 0; cascade[j] = hi * 8 + lo; }
        for (uint32_t j = 0; j < n; j++) for (int m = 0; m < 8; m++) if (cascade[j] >> m & 1) copy(o, i, 8);
    }
    uint32_t maps = copy(o, i, 6) + 1;
    for (uint32_t k = 0; k < maps; k++) {
        put(o, 16, 0);
        uint32_t sub = copy(o, i, 1) ? copy(o, i, 4) + 1 : 1;
        if (copy(o, i, 1)) {
            int cb = nbits((uint32_t)channels - 1);
            for (uint32_t s = copy(o, i, 8) + 1; s; s--) { copy(o, i, cb); copy(o, i, cb); }
        }
        if (copy(o, i, 2)) return 0;
        if (sub > 1) for (int c = 0; c < channels; c++) copy(o, i, 4);
        for (uint32_t s = 0; s < sub; s++) { copy(o, i, 8); copy(o, i, 8); copy(o, i, 8); }
    }
    uint32_t modes = copy(o, i, 6) + 1;
    md->mode_bits = nbits(modes - 1);
    for (uint32_t k = 0; k < modes; k++) {
        md->flag[k] = (uint8_t)copy(o, i, 1);
        put(o, 16, 0); put(o, 16, 0);
        copy(o, i, 8);
    }
    put(o, 1, 1);
    return 1;
}

/* ---------- Ogg pages, one packet each ---------- */
static uint32_t crc_tab[256];
static void crc_init(void) {
    if (crc_tab[1]) return;
    for (uint32_t i = 0; i < 256; i++) { uint32_t r = i << 24; for (int k = 0; k < 8; k++) r = r & 0x80000000u ? (r << 1) ^ 0x04c11db7u : r << 1; crc_tab[i] = r; }
}
static void w32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24); }
static uint32_t r32(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static uint32_t r16(const uint8_t *p) { return p[0] | p[1] << 8; }

static size_t page(uint8_t *o, const uint8_t *pkt, uint32_t n, uint32_t seq, int flags) {
    uint32_t segs = n / 255 + 1;
    if (segs > 255) return 0;
    memcpy(o, "OggS", 4); o[4] = 0; o[5] = (uint8_t)flags;
    memset(o + 6, 0, 8);              /* positions are not needed: no last page, no trimming */
    w32(o + 14, 1); w32(o + 18, seq); w32(o + 22, 0); o[26] = (uint8_t)segs;
    for (uint32_t k = 0; k < segs; k++) o[27 + k] = k + 1 < segs ? 255 : (uint8_t)(n % 255);
    memcpy(o + 27 + segs, pkt, n);
    size_t len = 27 + segs + n;
    uint32_t c = 0;
    for (size_t k = 0; k < len; k++) c = (c << 8) ^ crc_tab[(c >> 24) ^ o[k]];
    w32(o + 22, c);
    return len;
}

/* wem bytes -> mono float samples at the file's own rate. Returns the number of samples, or < 0. */
API int wem_decode(const uint8_t *w, int len, float *out, int cap, int *rate) {
    if (len < 0x60 || memcmp(w, "RIFF", 4) || memcmp(w + 8, "WAVE", 4)) return -1;
    const uint8_t *fmt = 0, *data = 0; uint32_t dn = 0, fn = 0;
    for (uint32_t p = 12; p + 8 <= (uint32_t)len;) {
        uint32_t n = r32(w + p + 4);
        if (!memcmp(w + p, "fmt ", 4)) { fmt = w + p + 8; fn = n; }
        if (!memcmp(w + p, "data", 4)) { data = w + p + 8; dn = n; break; }
        p += 8 + n + (n & 1);
    }
    if (!fmt || !data || fn < 0x42 || r16(fmt) != 0xffff || r16(fmt + 0x10) != 0x30) return -2;
    if (data + dn > w + len) dn = (uint32_t)(w + len - data);
    int ch = (int)r16(fmt + 2); uint32_t sr = r32(fmt + 4);
    const uint8_t *x = fmt + 0x18;
    int total = (int)r32(x); uint32_t seek = r32(x + 0x10), audio = r32(x + 0x14);
    int b1 = x[0x28], b0 = x[0x29];
    if (ch < 1 || ch > 2 || seek + 2 > dn || audio > dn) return -3;
    *rate = (int)sr;
    crc_init();
    size_t cap_o = (size_t)dn * 2 + 200000;
    uint8_t *ogg = malloc(cap_o), *pk = calloc(1, 70000);
    if (!ogg || !pk) { free(ogg); free(pk); return -4; }
    size_t at = 0; uint32_t seq = 0; int rc = -5;
    /* identification, comment */
    uint8_t id[30] = { 1, 'v', 'o', 'r', 'b', 'i', 's' }; id[11] = (uint8_t)ch; w32(id + 12, sr); id[28] = (uint8_t)(b0 << 4 | b1); id[29] = 1;
    at += page(ogg + at, id, 30, seq++, 2);
    uint8_t cm[16] = { 3, 'v', 'o', 'r', 'b', 'i', 's' }; cm[15] = 1;
    at += page(ogg + at, cm, 16, seq++, 0);
    /* setup */
    Modes md; memset(&md, 0, sizeof md);
    uint32_t n = r16(data + seek);
    if (seek + 2 + n > dn) goto end;
    { Out o = { pk, 65000 * 8, 0 }; In i = { data + seek + 2, n * 8, 0 };
      if (!setup(&o, &i, ch, &md)) goto end;
      at += page(ogg + at, pk, (o.at + 7) / 8, seq++, 0); }
    /* audio packets */
    int full = b0 == b1; double made = 0, want = (double)cap + (1 << b0) * 2;
    for (uint32_t p = audio; p + 2 <= dn;) {
        n = r16(data + p);
        if (!n || p + 2 + n > dn) break;
        const uint8_t *q = data + p + 2;
        uint32_t m = n;
        if (n > 60000 || at + n + 1000 > cap_o) break;
        if (full) memcpy(pk, q, n);
        else {
            memset(pk, 0, n + 4);
            Out o = { pk, (n + 4) * 8, 0 }; In i = { q, n * 8, 0 };
            put(&o, 1, 0);
            uint32_t mode = copy(&o, &i, md.mode_bits), rest = get(&i, 8 - md.mode_bits);
            if (md.flag[mode & 63]) {
                int next = 0;
                if (p + 2 + n + 3 <= dn && r16(q + n)) next = md.flag[q[n + 2] & ((1 << md.mode_bits) - 1)];
                put(&o, 1, (uint32_t)md.prev); put(&o, 1, (uint32_t)next);
            }
            md.prev = md.flag[mode & 63];
            put(&o, 8 - md.mode_bits, rest);
            int sh = o.at & 7; uint32_t b = o.at >> 3;        /* the rest, shifted by sh bits */
            for (uint32_t k = 1; k < n; k++, b++) { pk[b] |= (uint8_t)(q[k] << sh); pk[b + 1] |= (uint8_t)(q[k] >> (8 - sh)); }
            m = (o.at + (n - 1) * 8 + 7) / 8;
        }
        at += page(ogg + at, pk, m, seq++, 0);
        p += 2 + n;
        made += 1 << (md.prev ? b0 : b1);
        if (made / 4 > want) break;                /* two neighbouring blocks overlap: enough for sure */
    }
    { int err = 0; stb_vorbis *v = stb_vorbis_open_memory(ogg, (int)at, &err, 0);
      if (!v) { rc = -100 - err; goto end; }
      int got = 0, c; float **f;
      for (;;) {
          int k = stb_vorbis_get_frame_float(v, &c, &f);
          if (!k) break;
          for (int s = 0; s < k && got < cap && got < total; s++) out[got++] = ch == 1 ? f[0][s] : 0.5f * (f[0][s] + f[1][s]);
          if (got >= total || got >= cap) break;
      }
      stb_vorbis_close(v); rc = got; }
end:
    free(ogg); free(pk);
    return rc;
}

/* The length in samples and the rate, without decoding. */
API int wem_info(const uint8_t *w, int len, int *rate) {
    if (len < 0x60 || memcmp(w, "RIFF", 4)) return -1;
    uint32_t p = 12;
    if (memcmp(w + p, "fmt ", 4) || r16(w + p + 8) != 0xffff) return -2;
    *rate = (int)r32(w + p + 12);
    return (int)r32(w + p + 8 + 0x18);
}

/* ---------- what enemies say in a fight: "Platinum" ADPCM ---------- */
/* Each block begins with two samples and the size of the steps; then come 4 bits for every sample: how much it leaves
 * the straight line through the two before it. Worked out for vgmstream (its table is made here). First channel only. */
static const uint8_t *adpcm_data(const uint8_t *w, int len, const uint8_t **fmt, uint32_t *size) {
    if (len < 44 || memcmp(w, "RIFF", 4)) return 0;
    *fmt = 0;
    for (uint32_t p = 12; p + 8 <= (uint32_t)len;) {
        uint32_t n = r32(w + p + 4), left = (uint32_t)len - p - 8;
        if (!memcmp(w + p, "fmt ", 4) && n >= 16 && left >= 16) *fmt = w + p + 8;
        if (!memcmp(w + p, "data", 4)) {
            *size = n < left ? n : left;
            return *fmt && r16(*fmt) == 0x8311 && r16(*fmt + 2) && r16(*fmt + 12) / r16(*fmt + 2) >= 6 ? w + p + 8 : 0;
        }
        if (n > left) return 0;
        p += 8 + n + (n & 1);
    }
    return 0;
}

static int adpcm_info(const uint8_t *w, int len, int *rate) {
    const uint8_t *fmt; uint32_t size;
    if (!adpcm_data(w, len, &fmt, &size)) return -2;
    *rate = (int)r32(fmt + 4);
    return (int)(size / r16(fmt + 12)) * (2 * (r16(fmt + 12) / r16(fmt + 2)) - 8);
}

static int adpcm_decode(const uint8_t *w, int len, float *out, int cap) {
    static const int first[8] = { 0, 1, 2, 3, 5, 7, 10, 14 }, others[8] = { 1, 3, 5, 7, 10, 14, 20, 28 },
                     more[8] = { -1, 0, 0, 0, 1, 1, 2, 2 };
    const uint8_t *fmt; uint32_t size;
    const uint8_t *d = adpcm_data(w, len, &fmt, &size);
    if (!d) return -2;
    uint32_t block = r16(fmt + 12), bytes = block / r16(fmt + 2);
    int k = 0;
    for (; size >= block && k < cap; d += block, size -= block) {
        int a = (int16_t)r16(d), b = (int16_t)r16(d + 2), step = d[4] > 11 ? 11 : d[4];
        out[k++] = a / 32768.0f;
        if (k < cap) out[k++] = b / 32768.0f;
        for (uint32_t i = 0; i < 2 * (bytes - 5) && k < cap; i++) {
            int v = d[5 + i / 2] >> (i & 1 ? 4 : 0) & 15, up = v >= 8, m = up ? v - 8 : 7 - v;
            int by = step ? others[m] << (step - 1) : first[m], next = 2 * b - a + (up ? by : -by);
            step += more[m]; step = step < 0 ? 0 : step > 11 ? 11 : step;
            a = b; b = next > 32767 ? 32767 : next < -32768 ? -32768 : next;
            out[k++] = b / 32768.0f;
        }
    }
    return k;
}
