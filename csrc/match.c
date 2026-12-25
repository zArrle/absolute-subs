/* Finds known recordings in a live sound.
 *
 * The game plays the very same file every time a character says a line. So the newest fraction of a
 * second of its sound is compared with the beginning of every line (normalised cross-correlation,
 * done with FFTs): a line stands out by its exact wave form, whatever music and hits are mixed in.
 * Everything is mono at 8 kHz.
 */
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
} Bank;
typedef struct { int line, lag; float r; } Hit;

/* ---------- the parts that take the time, for two kinds of processors ---------- */
static float *window(void) {
    static float win[W]; static int ready = 0;
    if (!ready) { for (int i = 0; i < W; i++) win[i] = (float)sqrt(0.5 - 0.5 * cos(2 * PI * i / W)); ready = 1; }
    return win;
}
#define FN(name) plain_##name
#include "hot.c"
#undef FN
#if defined(__x86_64__) && defined(__GNUC__)
#pragma GCC push_options
#pragma GCC target ("avx2,fma")
#define FN(name) avx2_##name
#include "hot.c"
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
API int vm_search(void *bank, const float *x, const int *which, int count, float thr, Hit *hits, int cap) {
    return DO(search, bank, x, which, count, thr, hits, cap);
}
API float hv_compare(const float *x, const float *h, int n, int slack, int *shift) { return DO(compare, x, h, n, slack, shift); }

/* ---------- a bank of beginnings ---------- */
/* n: FFT size; lx: samples of live sound compared; lines may have begun up to n - lx samples before it.
 * half: compare only up to 2 kHz, for twice the speed and half the memory. */
API void *vm_bank(int n, int lx, int cap, int half) {
    Bank *b = calloc(1, sizeof *b);
    if (!b) return 0;
    b->n = n; b->lx = lx; b->cap = cap; b->norms = (n - lx) / STEP + 1; b->m = half ? n / 2 : n;
    b->f = calloc((size_t)cap, b->m + 2); b->inv = calloc((size_t)cap * b->norms, sizeof(float));   /* zeros: an empty place never matches */
    if (!b->f || !b->inv || !plan(n) || !plan(b->m)) { free(b->f); free(b->inv); free(b); return 0; }
    return b;
}
API void vm_free(void *p) { Bank *b = p; if (b) { free(b->f); free(b->inv); free(b); } }
API int vm_count(void *p) { return ((Bank *)p)->count; }

/* put a flattened line (its beginning, at most n samples are used) at place `at` (-1: at the end) */
API int vm_add(void *vp, const float *h, int len, int at) {
    Bank *b = vp; int n = b->n, m = b->m, d = n / m;
    if (at < 0) at = b->count;
    if (at >= b->cap) return -1;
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
    free(re); free(cs);
    if (at >= b->count) b->count = at + 1;
    return at;
}
