/* hoyovoice: the voice lines in the game's own files, and finding them in its live sound.
 *
 * Built into one small library that Python loads with ctypes:
 *   Windows  x86_64-w64-mingw32-gcc -O3 -march=x86-64-v2 -shared -static -s -o hoyovoice4.dll hoyovoice.c
 *   Linux    gcc -O3 -march=x86-64-v2 -fPIC -shared -fvisibility=hidden -o hoyovoice4.so hoyovoice.c -lm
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
    crc_init(); hv_fast(-1); plan(W);
    for (int m = 1024; m <= 8192; m *= 2) { plan(m); fold(m, 4); fold(m, 8); }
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
/* w x h pixels. Exact up to `most` (at most 250); where it is further, some number above that. */
#define IN(p) _mm_loadu_si128((const __m128i *)(p))
API int hv_distance(const uint8_t *mask, int w, int h, int most, float *out) {
    int wide = (w + 15) / 16 * 16, near = (most + 15) / 16, blocks = wide / 16;          /* 16 pixels at a time */
    uint8_t *up = malloc((size_t)wide * h + 1), *row = malloc(wide + 1), *some = calloc(blocks + 2 * near + 1, 1);
    uint16_t *side = malloc(sizeof(uint16_t) * (wide + 32 * near + 1));
    if (!up || !row || !some || !side || most < 1 || most > 250) { free(up); free(row); free(some); free(side); return -4; }
    const __m128i zero = _mm_setzero_si128(), all = _mm_set1_epi8(-1), limit = _mm_set1_epi8((char)most);
    const __m128i beyond = _mm_set1_epi16((short)((most + 1) * (most + 1)));
    memset(row + w, 1, wide - w); memset(side, 255, sizeof(uint16_t) * (wide + 32 * near));      /* beside the picture there is none */
    for (int y = 0; y < h; y++) {                    /* down the columns: how far it is to one above */
        uint8_t *o = up + (size_t)y * wide; memcpy(row, mask + (size_t)y * w, w);
        for (int x = 0; x < wide; x += 16)
            _mm_storeu_si128((__m128i *)(o + x), _mm_andnot_si128(_mm_cmpeq_epi8(IN(row + x), zero), _mm_adds_epu8(y ? IN(o + x - wide) : all, _mm_set1_epi8(1))));
    }
    for (int y = h - 1; y >= 0; y--) {               /* ...and up again: above or below */
        uint8_t *o = up + (size_t)y * wide; uint16_t *f = side + 16 * near; float *to = out + (size_t)y * w;
        for (int x = 0; x < wide; x += 16) {         /* its square, or the largest number */
            __m128i d = IN(o + x);
            if (y < h - 1) { d = _mm_min_epu8(d, _mm_adds_epu8(IN(o + x + wide), _mm_set1_epi8(1))); _mm_storeu_si128((__m128i *)(o + x), d); }
            __m128i far = _mm_xor_si128(_mm_cmpeq_epi8(_mm_subs_epu8(d, limit), zero), all), a = _mm_unpacklo_epi8(d, zero), b = _mm_unpackhi_epi8(d, zero);
            _mm_storeu_si128((__m128i *)(f + x), _mm_or_si128(_mm_mullo_epi16(a, a), _mm_unpacklo_epi8(far, far)));
            _mm_storeu_si128((__m128i *)(f + x + 8), _mm_or_si128(_mm_mullo_epi16(b, b), _mm_unpackhi_epi8(far, far)));
            some[near + x / 16] = _mm_movemask_epi8(far) != 0xFFFF;
        }
        for (int x = 0; x < wide; x += 16) {         /* along the row: the nearest of all, going further to both sides */
            float s[16]; int any = 0;
            for (int k = 0; k <= 2 * near; k++) any |= some[x / 16 + k];
            __m128i a = beyond, b = beyond;
            if (any) {
                a = IN(f + x); b = IN(f + x + 8);
                for (int d = 1; d <= most; d++) {
                    __m128i dd = _mm_set1_epi16((short)(d * d));
                    if (_mm_testz_si128(_mm_or_si128(_mm_subs_epu16(a, dd), _mm_subs_epu16(b, dd)), all)) break;      /* none gets any nearer */
                    a = _mm_min_epu16(a, _mm_adds_epu16(_mm_min_epu16(IN(f + x - d), IN(f + x + d)), dd));
                    b = _mm_min_epu16(b, _mm_adds_epu16(_mm_min_epu16(IN(f + x + 8 - d), IN(f + x + 8 + d)), dd));
                }
                a = _mm_min_epu16(a, beyond); b = _mm_min_epu16(b, beyond);
            }
            float *q = x + 16 <= w ? to + x : s;
            _mm_storeu_ps(q, _mm_sqrt_ps(_mm_cvtepi32_ps(_mm_unpacklo_epi16(a, zero)))); _mm_storeu_ps(q + 4, _mm_sqrt_ps(_mm_cvtepi32_ps(_mm_unpackhi_epi16(a, zero))));
            _mm_storeu_ps(q + 8, _mm_sqrt_ps(_mm_cvtepi32_ps(_mm_unpacklo_epi16(b, zero)))); _mm_storeu_ps(q + 12, _mm_sqrt_ps(_mm_cvtepi32_ps(_mm_unpackhi_epi16(b, zero))));
            if (q == s) memcpy(to + x, s, sizeof(float) * (w - x));
        }
    }
    free(up); free(row); free(some); free(side);
    return 0;
}
#undef IN
