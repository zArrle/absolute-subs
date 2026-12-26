/* Searching a bank: the inverse transform of a spectrum and what stands out of it, L numbers at a time. Included by
 * match.c twice, like hot.c: with L 4 for any processor, with L 8 for those with AVX2. */
typedef float FN(V) __attribute__((vector_size(4 * L)));
typedef float FN(VU) __attribute__((vector_size(4 * L), aligned(4)));            /* the same, anywhere in memory */
typedef int32_t FN(VI) __attribute__((vector_size(4 * L)));
#define V FN(V)
#define INLINE static inline __attribute__((always_inline))
#define MIX __builtin_shufflevector
#if L == 8
#define BACKWARDS(v) MIX(v, v, 7, 6, 5, 4, 3, 2, 1, 0)
#else
#define BACKWARDS(v) MIX(v, v, 3, 2, 1, 0)
#endif

#if L == 8
INLINE V FN(larger)(V a, V b) { return (V)_mm256_max_ps((__m256)a, (__m256)b); }
INLINE V FN(bytes)(const int8_t *p) { return (V)_mm256_cvtepi32_ps(_mm256_cvtepi8_epi32(_mm_loadl_epi64((const __m128i *)p))); }
#elif defined(__SSE4_1__)
INLINE V FN(larger)(V a, V b) { return (V)_mm_max_ps((__m128)a, (__m128)b); }
INLINE V FN(bytes)(const int8_t *p) { int32_t four; memcpy(&four, p, 4); return (V)_mm_cvtepi32_ps(_mm_cvtepi8_epi32(_mm_cvtsi32_si128(four))); }
#else
INLINE V FN(larger)(V a, V b) { FN(VI) m = a > b; return (V)((m & (FN(VI))a) | (~m & (FN(VI))b)); }
INLINE V FN(bytes)(const int8_t *p) { V v; for (int i = 0; i < L; i++) v[i] = p[i]; return v; }
#endif

/* L rows of L numbers become columns */
INLINE void FN(turn)(V *a) {
#if L == 8
    V b[8], c[8];
    for (int i = 0; i < 8; i += 2) {
        b[i] = MIX(a[i], a[i + 1], 0, 8, 1, 9, 4, 12, 5, 13); b[i + 1] = MIX(a[i], a[i + 1], 2, 10, 3, 11, 6, 14, 7, 15);
    }
    for (int i = 0; i < 8; i += 4) for (int j = 0; j < 2; j++) {
        c[i + 2 * j] = MIX(b[i + j], b[i + 2 + j], 0, 1, 8, 9, 4, 5, 12, 13);
        c[i + 2 * j + 1] = MIX(b[i + j], b[i + 2 + j], 2, 3, 10, 11, 6, 7, 14, 15);
    }
    for (int j = 0; j < 4; j++) {
        a[j] = MIX(c[j], c[4 + j], 0, 1, 2, 3, 8, 9, 10, 11); a[4 + j] = MIX(c[j], c[4 + j], 4, 5, 6, 7, 12, 13, 14, 15);
    }
#else
    V p = MIX(a[0], a[1], 0, 4, 1, 5), q = MIX(a[0], a[1], 2, 6, 3, 7), r = MIX(a[2], a[3], 0, 4, 1, 5), s = MIX(a[2], a[3], 2, 6, 3, 7);
    a[0] = MIX(p, r, 0, 1, 4, 5); a[1] = MIX(p, r, 2, 3, 6, 7); a[2] = MIX(q, s, 0, 1, 4, 5); a[3] = MIX(q, s, 2, 3, 6, 7);
#endif
}

/* The largest number of each of L rows */
INLINE V FN(largest)(V *a) {
#if L == 8
    for (int i = 0; i < 4; i++)
        a[i] = FN(larger)(MIX(a[2 * i], a[2 * i + 1], 0, 8, 1, 9, 4, 12, 5, 13), MIX(a[2 * i], a[2 * i + 1], 2, 10, 3, 11, 6, 14, 7, 15));
    for (int i = 0; i < 2; i++)
        a[i] = FN(larger)(MIX(a[2 * i], a[2 * i + 1], 0, 1, 8, 9, 4, 5, 12, 13), MIX(a[2 * i], a[2 * i + 1], 2, 3, 10, 11, 6, 7, 14, 15));
    return FN(larger)(MIX(a[0], a[1], 0, 1, 2, 3, 8, 9, 10, 11), MIX(a[0], a[1], 4, 5, 6, 7, 12, 13, 14, 15));
#else
    for (int i = 0; i < 2; i++)
        a[i] = FN(larger)(MIX(a[2 * i], a[2 * i + 1], 0, 4, 1, 5), MIX(a[2 * i], a[2 * i + 1], 2, 6, 3, 7));
    return FN(larger)(MIX(a[0], a[1], 0, 1, 4, 5), MIX(a[0], a[1], 2, 3, 6, 7));
#endif
}

/* The inverse transform of m = L * M numbers (xr + j xi, written over), of which only the first `rows` times L are wanted: into
 * yr, yi. One step first that leaves L transforms of M numbers, each in a lane of its own, and then those, side by side. */
static void FN(inverse)(const Fold *p, V *xr, V *xi, V *yr, V *yi, int rows) {
    const int M = p->m / L, B = M / L;
    const V *w = (const V *)p->lanes;
    for (int j = 0; j < B; j++) {
        V r[L], i[L];
        for (int s = 0; s < L; s++) { r[s] = xr[j + s * B]; i[s] = xi[j + s * B]; }
#if L == 8
        const V h = { .70710678f, .70710678f, .70710678f, .70710678f, .70710678f, .70710678f, .70710678f, .70710678f };
        V ar = r[0] + r[4], ai = i[0] + i[4], br = r[0] - r[4], bi = i[0] - i[4], cr = r[2] + r[6], ci = i[2] + i[6], dr = i[6] - i[2], di = r[2] - r[6];
        V e0r = ar + cr, e0i = ai + ci, e2r = ar - cr, e2i = ai - ci, e1r = br + dr, e1i = bi + di, e3r = br - dr, e3i = bi - di;
        ar = r[1] + r[5]; ai = i[1] + i[5]; br = r[1] - r[5]; bi = i[1] - i[5]; cr = r[3] + r[7]; ci = i[3] + i[7]; dr = i[7] - i[3]; di = r[3] - r[7];
        V o0r = ar + cr, o0i = ai + ci, o2r = ci - ai, o2i = ar - cr, tr = br + dr, ti = bi + di, ur = br - dr, ui = bi - di;
        V o1r = (tr - ti) * h, o1i = (tr + ti) * h, o3r = (ur + ui) * h, o3i = (ur - ui) * h;
        r[0] = e0r + o0r; i[0] = e0i + o0i; r[4] = e0r - o0r; i[4] = e0i - o0i;
        r[1] = e1r + o1r; i[1] = e1i + o1i; r[5] = e1r - o1r; i[5] = e1i - o1i;
        r[2] = e2r + o2r; i[2] = e2i + o2i; r[6] = e2r - o2r; i[6] = e2i - o2i;
        r[3] = e3r - o3r; i[3] = e3i + o3i; r[7] = e3r + o3r; i[7] = e3i - o3i;
#else
        V sr = r[0] + r[2], si = i[0] + i[2], ur = r[0] - r[2], ui = i[0] - i[2], vr = r[1] + r[3], vi = i[1] + i[3], qr = i[3] - i[1], qi = r[1] - r[3];
        r[0] = sr + vr; i[0] = si + vi; r[1] = ur + qr; i[1] = ui + qi; r[2] = sr - vr; i[2] = si - vi; r[3] = ur - qr; i[3] = ui - qi;
#endif
        for (int s = 1; s < L; s++, w += 2) { V t = r[s] * w[0] - i[s] * w[1]; i[s] = r[s] * w[1] + i[s] * w[0]; r[s] = t; }
        FN(turn)(r); FN(turn)(i);
        for (int s = 0; s < L; s++) { yr[j * L + s] = r[s]; yi[j * L + s] = i[s]; }
    }
    V *ar = yr, *ai = yi, *br = xr, *bi = xi;
    const float *f = p->steps;
    int n = M, s = 1;
    for (; n > 4; n /= 4, s *= 4) {
        const int q = n / 4 * s;
        for (int k = 0; k < n / 4; k++, f += 6) {
            const float w1r = f[0], w1i = f[1], w2r = f[2], w2i = f[3], w3r = f[4], w3i = f[5];
            const V *restrict cr = ar + s * k, *restrict ci = ai + s * k;
            V *restrict dr = br + 4 * s * k, *restrict di = bi + 4 * s * k;
            for (int j = 0; j < s; j++) {
                V sr = cr[j] + cr[j + 2 * q], si = ci[j] + ci[j + 2 * q], ur = cr[j] - cr[j + 2 * q], ui = ci[j] - ci[j + 2 * q];
                V vr = cr[j + q] + cr[j + 3 * q], vi = ci[j + q] + ci[j + 3 * q], qr = ci[j + 3 * q] - ci[j + q], qi = cr[j + q] - cr[j + 3 * q];
                V r1 = ur + qr, i1 = ui + qi, r2 = sr - vr, i2 = si - vi, r3 = ur - qr, i3 = ui - qi;
                dr[j] = sr + vr; di[j] = si + vi;
                dr[j + s] = r1 * w1r - i1 * w1i; di[j + s] = r1 * w1i + i1 * w1r;
                dr[j + 2 * s] = r2 * w2r - i2 * w2i; di[j + 2 * s] = r2 * w2i + i2 * w2r;
                dr[j + 3 * s] = r3 * w3r - i3 * w3i; di[j + 3 * s] = r3 * w3i + i3 * w3r;
            }
        }
        V *t = ar; ar = br; br = t; t = ai; ai = bi; bi = t;
    }
    /* the last step, only as far as it is wanted (over what it is made of, if that is in yr, yi) */
    for (int j = 0; j < s; j++) {
        V x0r = ar[j], x0i = ai[j], x1r = ar[j + s], x1i = ai[j + s];
        if (n == 4) {
            V x2r = ar[j + 2 * s], x2i = ai[j + 2 * s], x3r = ar[j + 3 * s], x3i = ai[j + 3 * s];
            V sr = x0r + x2r, si = x0i + x2i, vr = x1r + x3r, vi = x1i + x3i, ur = x0r - x2r, ui = x0i - x2i, qr = x3i - x1i, qi = x1r - x3r;
            yr[j] = sr + vr; yi[j] = si + vi;
            if (j + s < rows) { yr[j + s] = ur + qr; yi[j + s] = ui + qi; }
            if (j + 2 * s < rows) { yr[j + 2 * s] = sr - vr; yi[j + 2 * s] = si - vi; }
            if (j + 3 * s < rows) { yr[j + 3 * s] = ur - qr; yi[j + 3 * s] = ui - qi; }
        } else {
            yr[j] = x0r + x1r; yi[j] = x0i + x1i;
            if (j + s < rows) { yr[j + s] = x0r - x1r; yi[j + s] = x0i - x1i; }
        }
    }
}

/* The best agreement anywhere: y, count times `each` rows, and the norm of each of these places */
INLINE float FN(best)(const V *y, const float *inv, int count, int each) {
    V best = { 0 };
    for (int q = 0; q < count; q += L) {
        V a[L], norms = { 0 };
        for (int k = 0; k < L; k++) {
            a[k] = q + k < count ? y[(q + k) * each] : (V){ 0 };
            for (int e = 1; e < each; e++) if (q + k < count) a[k] = FN(larger)(a[k], y[(q + k) * each + e]);
        }
        if (q + L <= count) norms = *(const FN(VU) *)(inv + q);
        else memcpy(&norms, inv + q, sizeof(float) * (count - q));
        best = FN(larger)(best, FN(largest)(a) * norms);
    }
    float b = 0;
    for (int k = 0; k < L; k++) b = best[k] > b ? best[k] : b;
    return b;
}

/* Compare the newest lx samples (flattened) with the lines. Hits with r >= thr, best peak of each line;
 * lag = how many samples before the piece the line began. Returns their number. */
static int FN(search)(const Bank *b, const Asked *x, const int *which, int count, float thr, Hit *hits, int cap) {
    const int m = b->m, d = b->n / m, half = m / 2, step = STEP / d, places = b->norms - 1, each = step / L, rows = places * each;
    const Fold *p = fold(m, L);
    int found = 0, total = which ? count : b->count;
    const size_t room = m + 17 * 16;                       /* (not a power of two: the parts would get into each other's way in the cache) */
    char *mem = malloc(sizeof(float) * room * 4 + 64);
    if (!mem) return 0;
    float *re = (float *)(((uintptr_t)mem + 63) & ~(uintptr_t)63), *im = re + room, *yr = im + room, *yi = yr + room;
    const V *xr = (const V *)x->re, *xi = (const V *)x->im;
    for (int i = 0;;) {
        int two[2], got = 0;
        for (; i < total && got < 2; i++) { int l = which ? which[i] : i; if (b->some[l]) two[got++] = l; }
        if (!got) break;
        if (got == 1) two[1] = two[0];
        const int8_t *a = b->f + (size_t)two[0] * (m + 2), *ai = a + half + 1, *c = b->f + (size_t)two[1] * (m + 2), *ci = c + half + 1;
        /* conj(X) * (A + jC), as a full complex spectrum: the inverse has the first line in re and the second in im */
        for (int k = 0; k < half; k += L) {
            V ur = xr[k / L], ui = xi[k / L], ar = FN(bytes)(a + k), aj = FN(bytes)(ai + k), cr = FN(bytes)(c + k), cj = FN(bytes)(ci + k);
            V pr = ur * ar + ui * aj, pi = ur * aj - ui * ar, qr = ur * cr + ui * cj, qi = ur * cj - ui * cr;
            *(V *)(re + k) = pr - qi; *(V *)(im + k) = pi + qr;
            V mr = pr + qi, mi = qr - pi;                  /* for the mirrored half: conj(P) + j conj(Q) */
            *(FN(VU) *)(re + m - k - L + 1) = BACKWARDS(mr); *(FN(VU) *)(im + m - k - L + 1) = BACKWARDS(mi);
        }
        re[half] = x->top[0] * a[half] + x->top[1] * ai[half] - x->top[0] * ci[half] + x->top[1] * c[half];
        im[half] = x->top[0] * ai[half] - x->top[1] * a[half] + x->top[0] * c[half] + x->top[1] * ci[half];
        FN(inverse)(p, (V *)re, (V *)im, (V *)yr, (V *)yi, rows);
        for (int s = 0; s < got; s++) {
            const float *y = s ? yi : yr, *inv = b->inv + (size_t)two[s] * b->norms;
            float best = FN(best)((const V *)y, inv, places, each) * x->norm;
            if (best < thr || found == cap) continue;
            int at = 0; best = 0;                          /* where was it? */
            for (int k = 0; k < places * step; k++) { float v = y[k] * inv[k / step]; if (v > best) { best = v; at = k; } }
            hits[found].line = two[s]; hits[found].lag = at * d; hits[found++].r = best * x->norm;
        }
    }
    free(mem);
    return found;
}
#undef V
#undef INLINE
#undef MIX
#undef BACKWARDS
