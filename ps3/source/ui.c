/* Zeichenfunktionen fuer die Oberflaeche der PS3-App, siehe ui.h */
#include <math.h>
#include <string.h>
#include "ui.h"
#include "font_aa.h"
#include "te_logo.h"

/* Farbmischung ohne Division: Divisionen sind auf der PPU sehr langsam, und das hier laeuft
 * fuer jedes Overlay-Pixel in jedem Bild. Rot+Blau und Gruen werden je in einem Schritt gemischt. */
static inline u32 mix(u32 d, u32 c, int a)
{
	if (a >= 255) return c;
	if (a <= 0) return d;
	u32 a2 = (u32)a + ((u32)a >> 7);      /* 0..255 -> 0..256 */
	u32 ia = 256 - a2;
	u32 rb = (((c & 0xff00ff) * a2 + (d & 0xff00ff) * ia) >> 8) & 0xff00ff;
	u32 g = (((c & 0x00ff00) * a2 + (d & 0x00ff00) * ia) >> 8) & 0x00ff00;
	return rb | g;
}

static inline void put(surf *s, int x, int y, u32 c, int a)
{
	if ((unsigned)x < (unsigned)s->w && (unsigned)y < (unsigned)s->h) {
		u32 *p = s->p + y * s->w + x;
		*p = mix(*p, c, a);
	}
}

static int clip(surf *s, int *x, int *y, int *w, int *h)
{
	if (*x < 0) { *w += *x; *x = 0; }
	if (*y < 0) { *h += *y; *y = 0; }
	if (*x + *w > s->w) *w = s->w - *x;
	if (*y + *h > s->h) *h = s->h - *y;
	return *w > 0 && *h > 0;
}

void ui_rect(surf *s, int x, int y, int w, int h, u32 c)
{
	if (!clip(s, &x, &y, &w, &h)) return;
	for (int j = 0; j < h; j++) {
		u32 *p = s->p + (y + j) * s->w + x;
		for (int i = 0; i < w; i++) p[i] = c;
	}
}

void ui_blend(surf *s, int x, int y, int w, int h, u32 c, int a)
{
	if (a >= 255) { ui_rect(s, x, y, w, h, c); return; }
	if (!clip(s, &x, &y, &w, &h)) return;
	for (int j = 0; j < h; j++) {
		u32 *p = s->p + (y + j) * s->w + x;
		for (int i = 0; i < w; i++) p[i] = mix(p[i], c, a);
	}
}

void ui_hgrad(surf *s, int x, int y, int w, int h, u32 c0, u32 c1, int a)
{
	for (int i = 0; i < w; i++) {
		int t = w > 1 ? i * 255 / (w - 1) : 0;
		ui_blend(s, x + i, y, 1, h, mix(c0, c1, t), a);
	}
}

/* Deckung eines Pixels in einem abgerundeten Rechteck (0..1) */
static float rr_cov(float px, float py, int x, int y, int w, int h, float r)
{
	float cx = px < x + r ? x + r : (px > x + w - r ? x + w - r : px);
	float cy = py < y + r ? y + r : (py > y + h - r ? y + h - r : py);
	float dx = px - cx, dy = py - cy;
	float d = sqrtf(dx * dx + dy * dy);
	float c = r + 0.5f - d;
	return c < 0 ? 0 : (c > 1 ? 1 : c);
}

void ui_rrect(surf *s, int x, int y, int w, int h, int r, u32 c, int a)
{
	if (r * 2 > h) r = h / 2;
	if (r * 2 > w) r = w / 2;
	/* Mittelteil ohne Ecken schnell */
	ui_blend(s, x, y + r, w, h - 2 * r, c, a);
	for (int j = 0; j < r; j++) {
		for (int pass = 0; pass < 2; pass++) {
			int yy = pass ? y + h - 1 - j : y + j;
			ui_blend(s, x + r, yy, w - 2 * r, 1, c, a);
			for (int i = 0; i < r; i++) {
				float cov = rr_cov(x + i + 0.5f, yy + 0.5f, x, y, w, h, r);
				if (cov > 0) {
					put(s, x + i, yy, c, (int)(a * cov));
					put(s, x + w - 1 - i, yy, c, (int)(a * cov));
				}
			}
		}
	}
}

void ui_rrect_line(surf *s, int x, int y, int w, int h, int r, int t, u32 c, int a)
{
	if (r * 2 > h) r = h / 2;
	if (r * 2 > w) r = w / 2;
	/* gerade Kanten */
	ui_blend(s, x + r, y, w - 2 * r, t, c, a);
	ui_blend(s, x + r, y + h - t, w - 2 * r, t, c, a);
	ui_blend(s, x, y + r, t, h - 2 * r, c, a);
	ui_blend(s, x + w - t, y + r, t, h - 2 * r, c, a);
	/* vier Ecken (je r x r) mit Kantenglaettung */
	for (int q = 0; q < 4; q++) {
		int cx0 = (q & 1) ? x + w - r : x, cy0 = (q & 2) ? y + h - r : y;
		for (int yy = cy0; yy < cy0 + r; yy++)
			for (int xx = cx0; xx < cx0 + r; xx++) {
				float o = rr_cov(xx + 0.5f, yy + 0.5f, x, y, w, h, r);
				if (o <= 0) continue;
				float in = rr_cov(xx + 0.5f, yy + 0.5f, x + t, y + t, w - 2 * t, h - 2 * t, r > t ? r - t : 0);
				float cov = o - in;
				if (cov > 0) put(s, xx, yy, c, (int)(a * cov));
			}
	}
}

void ui_circle(surf *s, int cx, int cy, int r, u32 c, int a)
{
	for (int yy = cy - r - 1; yy <= cy + r + 1; yy++)
		for (int xx = cx - r - 1; xx <= cx + r + 1; xx++) {
			float dx = xx + 0.5f - cx, dy = yy + 0.5f - cy;
			float cov = r + 0.5f - sqrtf(dx * dx + dy * dy);
			if (cov > 0) put(s, xx, yy, c, (int)(a * (cov > 1 ? 1 : cov)));
		}
}

/* ------------------------------------------------------------------ Text */

static const char *utf8_next(const char *t, u32 *cp)
{
	const unsigned char *u = (const unsigned char *)t;
	if (u[0] < 0x80) { *cp = u[0]; return t + 1; }
	if ((u[0] & 0xe0) == 0xc0 && u[1]) { *cp = ((u[0] & 0x1f) << 6) | (u[1] & 0x3f); return t + 2; }
	if ((u[0] & 0xf0) == 0xe0 && u[1] && u[2]) {
		*cp = ((u[0] & 0x0f) << 12) | ((u[1] & 0x3f) << 6) | (u[2] & 0x3f); return t + 3;
	}
	*cp = '?';
	return t + 1;
}

static const aa_glyph *find(const aa_font *f, u32 cp)
{
	int lo = 0, hi = f->count - 1;
	while (lo <= hi) {
		int m = (lo + hi) / 2;
		if (f->g[m].cp == cp) return &f->g[m];
		if (f->g[m].cp < cp) lo = m + 1; else hi = m - 1;
	}
	return cp != '?' ? find(f, '?') : 0;
}

int ui_text(surf *s, int font, int x, int y, u32 c, int a, const char *t)
{
	const aa_font *f = &aa_fonts[font];
	while (*t) {
		u32 cp;
		t = utf8_next(t, &cp);
		const aa_glyph *g = find(f, cp);
		if (!g) continue;
		const u8 *al = f->a + g->off;
		int gx = x + g->xo, gy = y + g->yo;
		for (int j = 0; j < g->h; j++) {
			int yy = gy + j;
			if ((unsigned)yy >= (unsigned)s->h) continue;
			u32 *row = s->p + yy * s->w;
			for (int i = 0; i < g->w; i++) {
				int v = al[j * g->w + i];
				int xx = gx + i;
				if (v && (unsigned)xx < (unsigned)s->w) row[xx] = mix(row[xx], c, v * a / 255);
			}
		}
		x += g->adv;
	}
	return x;
}

int ui_text_w(int font, const char *t)
{
	const aa_font *f = &aa_fonts[font];
	int w = 0;
	while (*t) {
		u32 cp;
		t = utf8_next(t, &cp);
		const aa_glyph *g = find(f, cp);
		if (g) w += g->adv;
	}
	return w;
}

void ui_text_c(surf *s, int font, int cx, int y, u32 c, int a, const char *t)
{
	ui_text(s, font, cx - ui_text_w(font, t) / 2, y, c, a, t);
}

void ui_text_r(surf *s, int font, int rx, int y, u32 c, int a, const char *t)
{
	ui_text(s, font, rx - ui_text_w(font, t), y, c, a, t);
}

int ui_font_ascent(int font) { return aa_fonts[font].ascent; }

/* ------------------------------------------------------------------ Logo und Bausteine */

void ui_logo(surf *s, int x, int y, int size, int a)
{
	const u8 *d = size >= 72 ? te_logo_72 : te_logo_48;
	int n = size >= 72 ? 72 : 48;
	for (int j = 0; j < n; j++)
		for (int i = 0; i < n; i++) {
			const u8 *p = d + (j * n + i) * 4;
			if (p[3]) put(s, x + i, y + j, (p[0] << 16) | (p[1] << 8) | p[2], p[3] * a / 255);
		}
}

void ui_toggle(surf *s, int x, int y, int h, int on, int a)
{
	int w = h * 2 - h / 4;
	ui_rrect(s, x, y, w, h, h / 2, on ? C_GREEN : 0x3a4070, a);
	int r = h / 2 - h / 8;
	int cx = on ? x + w - h / 2 : x + h / 2;
	ui_circle(s, cx, y + h / 2, r, C_WHITE, a);
}

void ui_spinner(surf *s, int cx, int cy, int r, int dot, float phase, u32 c)
{
	for (int i = 0; i < 12; i++) {
		float ang = (float)i / 12.0f * 6.2831853f;
		float age = phase - (float)i / 12.0f;
		age -= floorf(age);                     /* 0 = gerade aktiv, 1 = alt */
		int al = 40 + (int)(215 * (1.0f - age) * (1.0f - age));
		ui_circle(s, cx + (int)(sinf(ang) * r), cy - (int)(cosf(ang) * r), dot, c, al);
	}
}

void ui_ps_button(surf *s, int font, int cx, int y, const char *sym, u32 c, int a)
{
	int asc = ui_font_ascent(font);
	int r = asc * 3 / 5 + 2;
	int cy = y - asc / 2 + 1;
	ui_circle(s, cx, cy, r, 0x1c2244, a);
	ui_circle(s, cx, cy, r - 2, 0x262d58, a);
	ui_text_c(s, font, cx, y - 1, c, a, sym);
}
