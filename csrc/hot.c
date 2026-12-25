/* What takes the time: the transform, flattening, searching a bank, comparing two pieces. Included twice by
 * match.c, once for any processor and once for those with AVX2, with FN() giving each its own names. */

/* forward transform; the inverse is the same with re and im swapped. Result in re/im. */
static void FN(fft)(const Plan *p, float *restrict re, float *restrict im, float *restrict tr, float *restrict ti) {
    int n = p->n, m = 1, l = n / 4;
    float *xr = re, *xi = im, *yr = tr, *yi = ti;
    if (l >= 4) {                                  /* the first pass by itself: written so that it goes many at a time */
        const float *restrict ar = re, *restrict br = ar + l, *restrict cr = br + l, *restrict dr = cr + l,
                    *restrict ai = im, *restrict bi = ai + l, *restrict ci = bi + l, *restrict di = ci + l,
                    *restrict w1r = p->first, *restrict w1i = w1r + l, *restrict w2r = w1i + l, *restrict w2i = w2r + l,
                    *restrict w3r = w2i + l, *restrict w3i = w3r + l;
        for (int j = 0; j < l; j++) {
            float sr = ar[j] + cr[j], si = ai[j] + ci[j], ur = ar[j] - cr[j], ui = ai[j] - ci[j];
            float vr = br[j] + dr[j], vi = bi[j] + di[j], qr = bi[j] - di[j], qi = dr[j] - br[j];
            float r1 = ur + qr, i1 = ui + qi, r2 = sr - vr, i2 = si - vi, r3 = ur - qr, i3 = ui - qi;
            tr[4 * j] = sr + vr; tr[4 * j + 1] = r1 * w1r[j] - i1 * w1i[j]; tr[4 * j + 2] = r2 * w2r[j] - i2 * w2i[j]; tr[4 * j + 3] = r3 * w3r[j] - i3 * w3i[j];
            ti[4 * j] = si + vi; ti[4 * j + 1] = r1 * w1i[j] + i1 * w1r[j]; ti[4 * j + 2] = r2 * w2i[j] + i2 * w2r[j]; ti[4 * j + 3] = r3 * w3i[j] + i3 * w3r[j];
        }
        xr = tr; xi = ti; yr = re; yi = im; m = 4; l /= 4;
    }
    while (l >= 1) {
        for (int j = 0; j < l; j++) {
            const float w1r = p->wr[j * m], w1i = p->wi[j * m], w2r = p->wr[2 * j * m], w2i = p->wi[2 * j * m],
                        w3r = p->wr[3 * j * m], w3i = p->wi[3 * j * m];
            const float *restrict ar = xr + j * m, *restrict ai = xi + j * m, *restrict br = ar + l * m, *restrict bi = ai + l * m,
                        *restrict cr = br + l * m, *restrict ci = bi + l * m, *restrict dr = cr + l * m, *restrict di = ci + l * m;
            float *restrict y0r = yr + 4 * j * m, *restrict y0i = yi + 4 * j * m, *restrict y1r = y0r + m, *restrict y1i = y0i + m,
                  *restrict y2r = y1r + m, *restrict y2i = y1i + m, *restrict y3r = y2r + m, *restrict y3i = y2i + m;
            for (int k = 0; k < m; k++) {
                float sr = ar[k] + cr[k], si = ai[k] + ci[k], ur = ar[k] - cr[k], ui = ai[k] - ci[k];
                float vr = br[k] + dr[k], vi = bi[k] + di[k], qr = bi[k] - di[k], qi = dr[k] - br[k];   /* q = -j (b - d) */
                float r1 = ur + qr, i1 = ui + qi, r2 = sr - vr, i2 = si - vi, r3 = ur - qr, i3 = ui - qi;
                y0r[k] = sr + vr; y0i[k] = si + vi;
                y1r[k] = r1 * w1r - i1 * w1i; y1i[k] = r1 * w1i + i1 * w1r;
                y2r[k] = r2 * w2r - i2 * w2i; y2i[k] = r2 * w2i + i2 * w2r;
                y3r[k] = r3 * w3r - i3 * w3i; y3i[k] = r3 * w3i + i3 * w3r;
            }
        }
        float *t = xr; xr = yr; yr = t; t = xi; xi = yi; yi = t;
        m *= 4;
        if (l == 2) { l = 0; } else l /= 4;
    }
    if (m < n) {                                   /* one radix-2 pass is left */
        int h = n / 2;
        for (int k = 0; k < h; k++) {
            float ar = xr[k], ai = xi[k], br = xr[k + h], bi = xi[k + h];
            yr[k] = ar + br; yi[k] = ai + bi; yr[k + h] = ar - br; yi[k + h] = ai - bi;
        }
        float *t = xr; xr = yr; yr = t; t = xi; xi = yi; yi = t;
    }
    if (xr != re) { memcpy(re, xr, sizeof(float) * n); memcpy(im, xi, sizeof(float) * n); }
}

/* Every short frame's spectrum is divided by its own smoothed magnitude, so neither a loud hit nor the
 * bass of the music outweighs the voice. `whole` (a clean line): parts much quieter than its loudest
 * part stay quiet, so that pauses don't count. */
static void FN(flat)(const float *x, int len, float *out, int whole) {
    const float *win = window();
    const Plan *p = plan(W);
    int frames = len / H + 2;
    float *acc = calloc((size_t)frames * H + W, sizeof(float));
    float *sr = malloc(sizeof(float) * W * 4), *si = sr + W, *tr = si + W, *ti = tr + W;
    float (*env)[W / 2 + 1] = malloc(sizeof(float) * (W / 2 + 1)), top = 0;
    for (int pass = whole ? 0 : 1; pass < 2; pass++)
        for (int f = 0; f < frames; f++) {
            int s0 = f * H - H;
            for (int i = 0; i < W; i++) { int k = s0 + i; sr[i] = (k >= 0 && k < len ? x[k] : 0) * win[i]; si[i] = 0; }
            FN(fft)(p, sr, si, tr, ti);
            float pw[W / 2 + 1], mean = 0;
            for (int k = 0; k <= W / 2; k++) { pw[k] = sr[k] * sr[k] + si[k] * si[k]; mean += pw[k]; }
            mean /= W / 2 + 1;
            if (!pass) { if (mean > top) top = mean; continue; }
            float fl = whole ? 0.01f * top : 0; if (4e-4f * mean > fl) fl = 4e-4f * mean; fl += 1e-9f;
            for (int k = 0; k <= W / 2; k++) {
                float s = 0; int a = k - SM < 0 ? 0 : k - SM, b = k + SM > W / 2 ? W / 2 : k + SM;
                for (int q = a; q <= b; q++) s += pw[q];
                (*env)[k] = 1.0f / sqrtf(s / (2 * SM + 1) + fl);
            }
            (*env)[0] = 0; (*env)[1] = 0; (*env)[2] = 0; (*env)[3] = 0; (*env)[W / 2] = 0;      /* below 60 Hz: nothing of a voice */
            for (int k = 0; k <= W / 2; k++) { sr[k] *= (*env)[k]; si[k] *= (*env)[k]; }
            for (int k = W / 2 + 1; k < W; k++) { sr[k] = sr[W - k]; si[k] = -si[W - k]; }
            FN(fft)(p, si, sr, ti, tr);                /* inverse */
            float *o = acc + f * H;
            for (int i = 0; i < W; i++) o[i] += sr[i] * win[i] * (1.0f / 16);
        }
    memcpy(out, acc + H, sizeof(float) * len);
    free(acc); free(sr); free(env);
}

/* Compare the newest lx samples (flattened) with the lines. Hits with r >= thr, best peak of each line;
 * lag = how many samples before the piece the line began. Returns their number. */
static int FN(search)(void *vp, const float *x, const int *which, int count, float thr, Hit *hits, int cap) {
    Bank *b = vp; int n = b->n, m = b->m, d = n / m, half = m / 2, step = STEP / d, found = 0;
    const Plan *p = plan(m);
    float *mem = malloc(sizeof(float) * (size_t)n * 6), *xr = mem, *xi = mem + n, *re = xi + n, *im = re + n, *tr = im + n, *ti = tr + n;
    if (!mem) return 0;
    memset(mem, 0, sizeof(float) * (size_t)n * 2);
    double e = 0;
    for (int i = 0; i < b->lx; i++) { xr[i] = x[i]; e += (double)x[i] * x[i]; }
    FN(fft)(plan(n), xr, xi, tr, ti);
    if (d > 1) {                                                   /* energy of the lower half band only */
        e = 0; xr[half] = xi[half] = 0;
        for (int k = 1; k < half; k++) e += (double)xr[k] * xr[k] + (double)xi[k] * xi[k];
        e = 2 * e / m;
    }
    if (e < 1e-6) { free(mem); return 0; }
    float nx = (float)(1.0 / sqrt(e));
    int total = which ? count : b->count;
    for (int i = 0; i < total; i += 2) {
        int l0 = which ? which[i] : i, l1 = i + 1 < total ? (which ? which[i + 1] : i + 1) : l0;
        const int8_t *a = b->f + (size_t)l0 * (m + 2), *ai = a + half + 1, *c = b->f + (size_t)l1 * (m + 2), *ci = c + half + 1;
        /* conj(X) * (A + jC), as a full complex spectrum: the inverse has line 0 in re and line 1 in im */
        for (int k = 0; k <= half; k++) {
            float pr = xr[k] * a[k] + xi[k] * ai[k], pi = xr[k] * ai[k] - xi[k] * a[k];
            float qr = xr[k] * c[k] + xi[k] * ci[k], qi = xr[k] * ci[k] - xi[k] * c[k];
            re[k] = pr - qi; im[k] = pi + qr;
            tr[k] = pr + qi; ti[k] = qr - pi;              /* for the mirrored half: conj(P) + j conj(Q) */
        }
        for (int k = 1; k < half; k++) { re[m - k] = tr[k]; im[m - k] = ti[k]; }
        FN(fft)(p, im, re, ti, tr);                            /* inverse: im/re swapped */
        for (int s = 0; s < (l1 != l0 ? 2 : 1); s++) {
            const float *y = s ? im : re, *inv = b->inv + (size_t)(s ? l1 : l0) * b->norms;
            float best = 0; int at = 0;
            for (int q = 0; q + 1 < b->norms; q++) {
                float mx = 0; const float *yy = y + q * step;
                for (int k = 0; k < step; k++) mx = yy[k] > mx ? yy[k] : mx;
                float v = mx * inv[q];
                if (v > best) { best = v; at = q; }
            }
            best *= nx;
            if (best >= thr && found < cap) {
                const float *yy = y + at * step; int k = 0;
                for (int j = 1; j < step; j++) if (yy[j] > yy[k]) k = j;
                hits[found].line = s ? l1 : l0; hits[found].lag = (at * step + k) * d; hits[found++].r = best;
            }
        }
    }
    free(mem);
    return found;
}

/* The best agreement of two flattened pieces of n samples, one shifted by up to +-slack. Returns r and,
 * in *shift, by how much h had to move. h must have slack samples on either side. */
static float FN(compare)(const float *x, const float *h, int n, int slack, int *shift) {
    double ex = 0; float best = -1;
    for (int i = 0; i < n; i++) ex += (double)x[i] * x[i];
    for (int s = -slack; s <= slack; s++) {
        const float *p = h + s; float c = 0, e = 0;
        for (int i = 0; i < n; i++) { c += x[i] * p[i]; e += p[i] * p[i]; }
        float r = e > 1e-6f && ex > 1e-9 ? c / (float)sqrt(ex * e) : 0;
        if (r > best) { best = r; if (shift) *shift = s; }
    }
    return best;
}
