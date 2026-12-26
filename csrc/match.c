/* Finds known recordings in a live sound.
 *
 * The game plays the very same file every time a character says a line. So the newest fraction of a
 * second of its sound is compared with the beginning of every line (normalised cross-correlation,
 * done with FFTs): a line stands out by its exact wave form, whatever music and hits are mixed in.
 * Everything is mono at 8 kHz.
 */
#ifdef __SSE2__
#include <immintrin.h>
#endif
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define PI 3.14159265358979323846

/* ---------- complex FFT (Stockham, radix 4), real and imaginary parts apart ---------- */
typedef struct { int n; float *wr, *wi, *first; } Plan;       /* first: the factors of the first pass, in the order it needs them */
static Plan plans[16];

static Plan *plan(int n) {
    for (int k = 0; k < 16; k++) if (plans[k].n == n) return &plans[k];
    for (int k = 0; k < 16; k++) if (!plans[k].n) {
        plans[k].wr = malloc(sizeof(float) * n); plans[k].wi = malloc(sizeof(float) * n);
        for (int i = 0; i < n; i++) { plans[k].wr[i] = (float)cos(2 * PI * i / n); plans[k].wi[i] = (float)-sin(2 * PI * i / n); }
        int l = n / 4;
        float *f = plans[k].first = malloc(sizeof(float) * 6 * l);
        for (int j = 0; j < l; j++) for (int q = 0; q < 3; q++) { f[2 * q * l + j] = plans[k].wr[(q + 1) * j]; f[(2 * q + 1) * l + j] = plans[k].wi[(q + 1) * j]; }
        plans[k].n = n;
        return &plans[k];
    }
    return 0;
}

/* ---------- flattening ---------- */
#define W 512
#define H 256
#define SM 4            /* +-4 bins */

/* A bank of the beginnings of lines */
#define STEP 16
typedef struct {
    int n, lx, cap, count, norms;
    int m;              /* size of the inverse FFT: n, or n/2 when only the lower half of the band is compared */
    int8_t *f;          /* spectra: m/2+1 complex, 8 bits each */
    float *inv;         /* 1/|h| for the piece starting at every STEP-th sample */
    uint8_t *some;      /* whether there is any voice in it: nothing else can ever be found */
    int ours;           /* f and inv are to be freed */
} Bank;
typedef struct { int line, lag; float r; } Hit;

/* What is looked for: the spectrum of the newest sound (of its lower half band, if only that is compared) */
typedef struct { float *re, *im, top[2], norm; void *mem; } Asked;

/* ---------- the factors for the inverse transform of a search, which goes L numbers at a time ---------- */
typedef struct { int m; float *lanes, *steps; } Fold;
static Fold folds[2][8];

static float *aligned(size_t floats, void **mem) {
    char *p = *mem = malloc(sizeof(float) * floats + 64);
    return p ? (float *)(((uintptr_t)p + 63) & ~(uintptr_t)63) : 0;
}
static const Fold *fold(int m, int l) {
    Fold *f = folds[l == 8];
    while (f->m && f->m != m) f++;
    if (f->m) return f;
    int M = m / l; void *mem;
    float *w = f->lanes = aligned(2 * (size_t)m, &mem), *s = f->steps = malloc(sizeof(float) * 2 * M);
    for (int j = 0; j < M; j += l) for (int r = 1; r < l; r++) {
        for (int k = 0; k < l; k++) *w++ = (float)cos(2 * PI * (j + k) * r / m);
        for (int k = 0; k < l; k++) *w++ = (float)sin(2 * PI * (j + k) * r / m);
    }
    for (int n = M; n > 4; n /= 4) for (int k = 0; k < n / 4; k++) for (int r = 1; r < 4; r++) {
        *s++ = (float)cos(2 * PI * k * r / n); *s++ = (float)sin(2 * PI * k * r / n);
    }
    f->m = m;
    return f;
}

/* ---------- the parts that take the time, for two kinds of processors ---------- */
static float *window(void) {
    static float win[W]; static int ready = 0;
    if (!ready) { for (int i = 0; i < W; i++) win[i] = (float)sqrt(0.5 - 0.5 * cos(2 * PI * i / W)); ready = 1; }
    return win;
}
#define FN(name) plain_##name
#include "hot.c"
#define L 4
#include "fold.h"
#undef L
#undef FN
#if defined(__x86_64__) && defined(__GNUC__)
#pragma GCC push_options
#pragma GCC target ("avx2,fma")
#define FN(name) avx2_##name
#include "hot.c"
#define L 8
#include "fold.h"
#undef L
#undef FN
#pragma GCC pop_options
static int fast;                                   /* this processor has AVX2 */
#define DO(name, ...) (fast ? avx2_##name(__VA_ARGS__) : plain_##name(__VA_ARGS__))
API int hv_fast(int wanted) {                      /* 1, 0, or -1: whatever the processor can do. Returns what is used */
    __builtin_cpu_init();
    return fast = wanted && __builtin_cpu_supports("avx2") && __builtin_cpu_supports("fma");
}
#else
#define DO(name, ...) plain_##name(__VA_ARGS__)
API int hv_fast(int wanted) { return 0; }
#endif
API void vm_flat(const float *x, int len, float *out, int whole) { DO(flat, x, len, out, whole); }

/* The newest lx samples (flattened), ready to be looked for in banks of this shape. 0: there is nothing in them */
static int ask(const Bank *b, const float *x, Asked *q) {
    int n = b->n, m = b->m, half = m / 2, wide = half + 8;
    float *t = calloc(4 * (size_t)n, sizeof(float)), *xr = t, *xi = t + n;
    q->re = aligned(2 * (size_t)wide, &q->mem);
    if (!t || !q->mem) { free(t); free(q->mem); return 0; }
    q->im = q->re + wide;
    double e = 0;
    for (int i = 0; i < b->lx; i++) { xr[i] = x[i]; e += (double)x[i] * x[i]; }
    DO(fft, plan(n), xr, xi, xi + n, xi + 2 * n);
    if (n > m) {                                                   /* energy of the lower half band only */
        e = 0; xr[half] = xi[half] = 0;
        for (int k = 1; k < half; k++) e += (double)xr[k] * xr[k] + (double)xi[k] * xi[k];
        e = 2 * e / m;
    }
    memcpy(q->re, xr, sizeof(float) * half); memcpy(q->im, xi, sizeof(float) * half);
    q->top[0] = xr[half]; q->top[1] = xi[half];
    free(t);
    if (e < 1e-6) { free(q->mem); return 0; }
    q->norm = (float)(1.0 / sqrt(e));
    return 1;
}
API int vm_search(void *bank, const float *x, const int *which, int count, float thr, Hit *hits, int cap) {
    Asked q;
    if (!ask(bank, x, &q)) return 0;
    int k = DO(search, bank, &q, which, count, thr, hits, cap);
    free(q.mem);
    return k;
}
/* The same in several banks of one shape. found: how many hits in each; they come one bank after the other */
API int vm_search_all(void **banks, int count, const float *x, float thr, Hit *hits, int cap, int *found) {
    Asked q; int all = 0;
    memset(found, 0, sizeof(int) * count);
    if (!count || !ask(banks[0], x, &q)) return 0;
    for (int i = 0; i < count; i++) all += found[i] = DO(search, banks[i], &q, 0, 0, thr, hits + all, cap - all);
    free(q.mem);
    return all;
}
API float hv_compare(const float *x, const float *h, int n, int slack, int *shift) { return DO(compare, x, h, n, slack, shift); }

/* ---------- a bank of beginnings ---------- */
/* n: FFT size; lx: samples of live sound compared; lines may have begun up to n - lx samples before it.
 * half: compare only up to 2 kHz, for twice the speed and half the memory. */
API void vm_free(void *p) { Bank *b = p; if (b) { if (b->ours) { free(b->f); free(b->inv); } free(b->some); free(b); } }
static void some(Bank *b, int at) {
    const float *inv = b->inv + (size_t)at * b->norms;
    b->some[at] = 0;
    for (int k = 0; k < b->norms - 1; k++) if (inv[k] > 0) { b->some[at] = 1; break; }
}
/* made: 0, or what vm_made gave of a bank with this many lines: used where it is, not copied and never written to */
API void *vm_bank(int n, int lx, int cap, int half, const void *made) {
    Bank *b = calloc(1, sizeof *b);
    if (!b) return 0;
    b->n = n; b->lx = lx; b->cap = cap; b->norms = (n - lx) / STEP + 1; b->m = half ? n / 2 : n; b->ours = !made;
    size_t inv = (size_t)cap * b->norms, f = (size_t)cap * (b->m + 2);
    b->inv = made ? (float *)made : calloc(inv, sizeof(float));                    /* zeros: an empty place never matches */
    b->f = made ? (int8_t *)(b->inv + inv) : calloc(f, 1);
    b->some = calloc(cap, 1);
    if (!b->f || !b->inv || !b->some || !plan(n) || !plan(b->m) || !fold(b->m, 4) || !fold(b->m, 8)) { vm_free(b); return 0; }
    if (made) { b->count = cap; for (int i = 0; i < cap; i++) some(b, i); }
    return b;
}
API int vm_count(void *p) { return ((Bank *)p)->count; }
/* All that is known of its lines: two pieces of memory, one after the other in a file (see made). Gives their sizes */
API void vm_made(void *p, const void **inv, size_t *inv_size, const void **f, size_t *f_size) {
    Bank *b = p;
    *inv = b->inv; *inv_size = (size_t)b->cap * b->norms * sizeof(float); *f = b->f; *f_size = (size_t)b->cap * (b->m + 2);
}

/* put a flattened line (its beginning, at most n samples are used) at place `at` (-1: at the end) */
API int vm_add(void *vp, const float *h, int len, int at) {
    Bank *b = vp; int n = b->n, m = b->m, d = n / m;
    if (at < 0) at = b->count;
    if (at >= b->cap || !b->ours) return -1;
    if (len > n) len = n;
    float *re = calloc(6 * (size_t)n, sizeof(float)), *im = re + n, *t = im + n, *lo = t + 2 * n, *li = lo + n;
    double *cs = malloc(sizeof(double) * (m + 1));
    if (!re || !cs) { free(re); free(cs); return -1; }
    memcpy(re, h, sizeof(float) * len);
    DO(fft, plan(n), re, im, t, t + n);
    if (d > 1) {                                                   /* its lower half band, as a signal */
        for (int k = 0; k < m / 2; k++) { lo[k] = re[k]; li[k] = im[k]; if (k) { lo[m - k] = re[k]; li[m - k] = -im[k]; } }
        re[m / 2] = im[m / 2] = 0;
        DO(fft, plan(m), li, lo, t, t + n);
        for (int i = 0; i < m; i++) lo[i] /= m;                    /* scaled like the search's result */
    } else memcpy(lo, h, sizeof(float) * len);
    cs[0] = 0;
    for (int i = 0; i < m; i++) cs[i + 1] = cs[i] + (double)lo[i] * lo[i];
    float *inv = b->inv + (size_t)at * b->norms;
    double scale = d > 1 ? 1.0 / (d * d) : 1, lx = (double)b->lx / d;
    for (int k = 0; k < b->norms; k++) {
        int s = k * STEP / d, e1 = s + b->lx / d; double e = cs[e1 > m ? m : e1] - cs[s];
        inv[k] = e * scale > 0.3 * lx * (d > 1 ? 0.35 : 1) ? (float)(1.0 / sqrt(e)) : 0;    /* hardly any voice there: can't tell */
    }
    float mx = 1e-9f;
    for (int k = 0; k <= m / 2; k++) { float a = fabsf(re[k]), c = fabsf(im[k]); if (a > mx) mx = a; if (c > mx) mx = c; }
    int8_t *f = b->f + (size_t)at * (m + 2); float q = 127.0f / mx;
    for (int k = 0; k <= m / 2; k++) { f[k] = (int8_t)lrintf(re[k] * q); f[m / 2 + 1 + k] = (int8_t)lrintf(im[k] * q); }
    for (int k = 0; k < b->norms; k++) inv[k] *= mx / 127.0f / m;     /* scale and the inverse FFT's 1/m in one */
    some(b, at);
    free(re); free(cs);
    if (at >= b->count) b->count = at + 1;
    return at;
}
