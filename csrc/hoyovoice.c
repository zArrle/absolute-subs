/* hoyovoice: the voice lines in the game's own files, and finding them in its live sound.
 *
 * Built into one small library that Python loads with ctypes:
 *   Windows  x86_64-w64-mingw32-gcc -O3 -march=x86-64-v2 -shared -static -s -o hoyovoice3.dll hoyovoice.c
 *   Linux    gcc -O3 -march=x86-64-v2 -fPIC -shared -fvisibility=hidden -o hoyovoice3.so hoyovoice.c -lm
 * (no -ffast-math for the decoder: it is only used for match.c, see the pragma below)
 */
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif
#include "wem.c"
#pragma GCC optimize ("fast-math")
#include "match.c"

#define LOW 8000

/* ---------- 48 kHz -> 8 kHz ---------- */
#define Q 6
#define TAPS (24 * Q)                    /* on either side */
static float low_pass[2 * TAPS + 1];
static double bessel(double x) { double s = 1, t = 1; for (int k = 1; k < 40; k++) { t *= x / 2 / k; s += t * t; } return s; }

API int hv_init(void) {
    double sum = 0;
    for (int i = -TAPS; i <= TAPS; i++) {
        double u = i * 0.94 / Q, v = i == 0 ? 1 : sin(PI * u) / (PI * u), a = (double)i / TAPS;
        low_pass[i + TAPS] = (float)(v * bessel(8 * sqrt(1 - a * a)) / bessel(8)); sum += low_pass[i + TAPS];
    }
    for (int i = 0; i <= 2 * TAPS; i++) low_pass[i] /= (float)sum;
    crc_init(); hv_fast(-1); plan(W); plan(2048); plan(4096); plan(8192);
    float a[W] = { 0 }, b[W]; vm_flat(a, W, b, 0);         /* fills the tables, so threads needn't */
    return 1;
}

/* Every 6th sample of the low-passed signal. x: n samples, of which the first and last TAPS (144) only
 * serve the filter. Returns how many were written: (n - 2 * TAPS + 5) / 6. */
API int hv_down(const float *x, int n, float *out) {
    int k = 0;
    for (int c = TAPS; c < n - TAPS; c += Q) {
        const float *p = x + c - TAPS; float s = 0;
        for (int i = 0; i <= 2 * TAPS; i++) s += p[i] * low_pass[i];
        out[k++] = s;
    }
    return k;
}

/* A plain WAV file (16 bits, mono). The games have none among their voices: the tests make theirs with it. */
static int wav_info(const uint8_t *w, int len, int *rate) {
    if (len < 46 || memcmp(w, "RIFF", 4) || memcmp(w + 12, "fmt ", 4) || r32(w + 16) != 16 || r16(w + 20) != 1
        || r16(w + 22) != 1 || r16(w + 34) != 16 || memcmp(w + 36, "data", 4)) return -2;
    *rate = (int)r32(w + 24);
    uint32_t n = r32(w + 40); if (n > (uint32_t)len - 44) n = (uint32_t)len - 44;
    return (int)(n / 2);
}
static int wav_decode(const uint8_t *w, int n, float *out, int cap) {
    if (n > cap) n = cap;
    for (int i = 0; i < n; i++) out[i] = (int16_t)r16(w + 44 + 2 * i) / 32768.0f;
    return n;
}

/* A voice file -> 8 kHz mono, at most cap samples. *total: the whole line's length at 8 kHz. */
API int hv_voice(const uint8_t *w, int len, float *out, int cap, int *total) {
    int rate = 0, n = wem_info(w, len, &rate), wav = 0, adpcm = 0;
    if (n == -2) wav = (n = wav_info(w, len, &rate)) != -2;
    if (n == -2) adpcm = (n = adpcm_info(w, len, &rate)) != -2;
    if (n <= 0 || rate < 8000) return n < 0 ? n : -9;
    double k = 48000.0 / rate;
    *total = (int)(n * k / Q);
    int need = (int)((cap * (double)Q + TAPS) / k) + 64; if (need > n) need = n;
    float *a = malloc(sizeof(float) * (need + 16)), *b = 0;
    if (!a) return -4;
    int got = wav ? wav_decode(w, n, a, need) : adpcm ? adpcm_decode(w, len, a, need) : wem_decode(w, len, a, need, &rate);
    if (got <= 0) { free(a); return got < 0 ? got : -9; }
    int m = (int)(got * k);
    b = calloc((size_t)m + 2 * TAPS + 16, sizeof(float));
    if (!b) { free(a); return -4; }
    if (rate == 48000) memcpy(b + TAPS, a, sizeof(float) * got);
    else for (int i = 0; i < m; i++) { double u = i / k; int j = (int)u; float f = (float)(u - j); b[TAPS + i] = a[j] * (1 - f) + (j + 1 < got ? a[j + 1] : 0) * f; }
    int o = (m + Q - 1) / Q; if (o > cap) o = cap;
    o = hv_down(b, 2 * TAPS + (o - 1) * Q + 1, out);
    free(a); free(b);
    return o;
}

/* The beginning of a voice file straight into a bank. Returns the line's length at 8 kHz. */
API int hv_learn(void *bank, int at, const uint8_t *w, int len) {
    Bank *b = bank; int total = 0;
    float *a = calloc(2 * (size_t)b->n, sizeof(float));
    if (!a) return -4;
    int n = hv_voice(w, len, a, b->n, &total);
    if (n > 0) { vm_flat(a, n, a + b->n, 1); vm_add(bank, a + b->n, n, at); }
    free(a);
    return n > 0 ? total : n;
}

/* The id of a file name in the game's packages (FNV-1, 64 bits, lower case, backslashes). */
API uint64_t hv_id(const char *s) {
    uint64_t h = 0xcbf29ce484222325ull;
    for (; *s; s++) { char c = *s >= 'A' && *s <= 'Z' ? (char)(*s + 32) : *s == '/' ? '\\' : *s; h *= 0x100000001b3ull; h ^= (uint8_t)c; }
    return h;
}

/* ---------- for drawing: how far every set pixel is from the nearest one that isn't ---------- */
/* The exact Euclidean distance (Felzenszwalb and Huttenlocher), w x h pixels. */
API int hv_distance(const uint8_t *mask, int w, int h, float *out) {
    int n = (w > h ? w : h) + 2;
    int *v = malloc(sizeof(int) * n); double *z = malloc(sizeof(double) * (n + 1)); float *f = malloc(sizeof(float) * n);
    if (!v || !z || !f) { free(v); free(z); free(f); return -4; }
    const float far = 1e9f;
    for (int x = 0; x < w; x++) {                    /* down and up the columns: the distance itself */
        float d = far;
        for (int y = 0; y < h; y++) { d = mask[(size_t)y * w + x] ? d + 1 : 0; out[(size_t)y * w + x] = d; }
        d = far;
        for (int y = h - 1; y >= 0; y--) { float *o = out + (size_t)y * w + x; d = mask[(size_t)y * w + x] ? d + 1 : 0; if (d < *o) *o = d; }
    }
    for (int y = 0; y < h; y++) {                    /* along the rows: the lowest of the parabolas */
        float *o = out + (size_t)y * w; int k = -1, any = 0;
        for (int x = 0; x < w; x++) { any |= o[x] > 0; f[x] = o[x] >= far ? 1e18f : o[x] * o[x]; }
        if (!any) continue;
        for (int q = 0; q < w; q++) {
            if (f[q] >= 1e18f) continue;
            double s = -1e18;
            while (k >= 0) {
                int p = v[k]; s = ((f[q] + (double)q * q) - (f[p] + (double)p * p)) / (2.0 * (q - p));
                if (s > z[k]) break;
                k--;
            }
            k++; v[k] = q; z[k] = k ? s : -1e18; z[k + 1] = 1e18;
        }
        if (k < 0) continue;                         /* nothing but set pixels anywhere */
        for (int q = 0, i = 0; q < w; q++) {
            while (z[i + 1] < q) i++;
            double d = q - v[i]; o[q] = (float)sqrt(d * d + f[v[i]]);
        }
    }
    free(v); free(z); free(f);
    return 0;
}
