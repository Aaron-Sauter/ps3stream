/* Bildschirme der PS3-App, siehe screens.h */
#include <stdio.h>
#include "screens.h"

const char *scr_quality_name(int quality)
{
	return quality >= 85 ? "Hoch" : quality >= 70 ? "Mittel" : "Niedrig";
}

static int foot_hint(surf *s, int f, int x, int y, const char *sym, u32 sc, int round, const char *label, float k)
{
	if (round) {
		int r = ui_font_ascent(f) * 3 / 5 + 2;
		ui_ps_button(s, f, x + r, y, sym, sc, 255);
		x += 2 * r + (int)(10 * k);
	} else {
		x = ui_text(s, f, x, y, sc, 255, sym) + (int)(8 * k);
	}
	x = ui_text(s, f, x, y, C_DIM, 255, label);
	return x + (int)(34 * k);
}

void scr_menu(surf *s, const ui_state *st)
{
	static const char *labels[MENU_ITEMS] = {
		"Auflösung", "Bildrate", "Qualität", "Ton", "Statistik", "PS3Stream beenden"
	};
	int big = s->h >= 1000;
	float k = s->h / 1080.0f;
	int fT = big ? F_TITLE : F_BODYB, fL = big ? F_BODYB : F_TEXTB, fV = big ? F_BODY : F_TEXT, fS = big ? F_TEXT : F_SMALL;
	int W = (int)(920 * k), rowh = (int)(76 * k), headh = (int)(124 * k), foot = (int)(84 * k);
	int H = headh + rowh * MENU_ITEMS + foot + (int)(16 * k);
	int x0 = (s->w - W) / 2, y0 = (s->h - H) / 2;
	int r = (int)(28 * k), pad = (int)(38 * k);

	/* Schatten nur als Rand rechts/unten (statt die ganze Flaeche zweimal zu ueberblenden) */
	int so = (int)(10 * k) + 1;
	ui_blend(s, x0 + r, y0 + H, W - r, so, 0x000000, 110);
	ui_blend(s, x0 + W, y0 + r, so, H - r + so, 0x000000, 110);
	ui_rrect(s, x0, y0, W, H, r, C_PANEL, 255);   /* deckend: kein Mischen noetig */
	ui_rrect_line(s, x0, y0, W, H, r, big ? 2 : 1, C_VIOLET, 190);

	/* Kopf: TEdev-Logo, Titel */
	int ls = big ? 72 : 48;
	int ly = y0 + (headh - ls) / 2;
	ui_logo(s, x0 + pad, ly, ls, 255);
	int tx = x0 + pad + ls + (int)(22 * k);
	ui_text(s, fT, tx, ly + ls / 2 + (int)(6 * k), C_WHITE, 255, "PS3Stream");
	ui_text(s, fS, tx, ly + ls - (int)(2 * k), C_DIM, 255, "Einstellungen");
	int tw = ui_text_w(fS, "dev");
	ui_text_r(s, fS, x0 + W - pad, ly + ls - (int)(2 * k), C_TE, 255, "dev");
	ui_text_r(s, fS, x0 + W - pad - tw, ly + ls - (int)(2 * k), C_WHITE, 255, "TE");
	ui_hgrad(s, x0 + pad, y0 + headh, W - 2 * pad, big ? 2 : 1, C_BLUE, C_VIOLET, 220);

	/* Eintraege */
	int y = y0 + headh + (int)(8 * k);
	for (int i = 0; i < MENU_ITEMS; i++) {
		int ry = y + i * rowh;
		int base = ry + rowh / 2 + ui_font_ascent(fL) / 2 - (int)(3 * k);
		if (i == st->menu_sel) {
			ui_rrect(s, x0 + pad / 2, ry + (int)(6 * k), W - pad, rowh - (int)(12 * k), (int)(16 * k), 0x262d5c, 235);
			ui_rrect(s, x0 + pad / 2 + (int)(8 * k), ry + (int)(20 * k), (int)(6 * k) + 1, rowh - (int)(40 * k),
			         (int)(3 * k) + 1, C_TE, 255);
		}
		u32 lc = i == MENU_ITEMS - 1 ? C_RED : (i == st->menu_sel ? C_WHITE : C_TEXT);
		ui_text(s, fL, x0 + pad + (int)(16 * k), base, lc, 255, labels[i]);
		int rx = x0 + W - pad - (int)(10 * k);
		if (i == 3 || i == 4) {
			int th = (int)(38 * k);
			ui_toggle(s, rx - (th * 2 - th / 4), ry + (rowh - th) / 2, th, i == 3 ? st->audio : st->stats, 255);
		} else if (i < 3) {
			char v[32];
			if (i == 0) snprintf(v, sizeof v, "%dp", st->res);
			else if (i == 1) snprintf(v, sizeof v, "%d fps", st->fps);
			else snprintf(v, sizeof v, "%s", scr_quality_name(st->quality));
			u32 ac = i == st->menu_sel ? C_TEXT : 0x4a5288;
			int aw = ui_text_w(fS, "▶"), vw = ui_text_w(fV, v);
			ui_text_r(s, fS, rx, base - (int)(2 * k), ac, 255, "▶");
			ui_text_r(s, fV, rx - aw - (int)(16 * k), base, C_BLUE, 255, v);
			ui_text_r(s, fS, rx - aw - vw - (int)(32 * k), base - (int)(2 * k), ac, 255, "◀");
		}
	}

	/* Fuss: Tastenhinweise */
	ui_blend(s, x0 + pad, y0 + H - foot, W - 2 * pad, 1, C_LINE, 255);
	int fy = y0 + H - foot / 2 + ui_font_ascent(fS) / 2 - (int)(2 * k);
	int x = x0 + pad;
	x = foot_hint(s, fS, x, fy, "▲▼", C_DIM, 0, "Auswählen", k);
	x = foot_hint(s, fS, x, fy, "◀▶", C_DIM, 0, "Ändern", k);
	x = foot_hint(s, fS, x, fy, "✕", C_PS_X, 1, "Umschalten", k);
	foot_hint(s, fS, x, fy, "○", C_PS_O, 1, "Schließen", k);
}

void scr_stats(surf *s, const char *line)
{
	if (!line || !line[0]) return;
	int big = s->h >= 1000;
	float k = s->h / 1080.0f;
	int f = big ? F_TEXT : F_SMALL;
	int h = (int)(54 * k), w = ui_text_w(f, line) + h + (int)(30 * k);
	int x = (int)(28 * k), y = (int)(28 * k);
	ui_rrect(s, x, y, w, h, h / 2, 0x0a0c18, 205);
	ui_rrect_line(s, x, y, w, h, h / 2, 1, C_LINE, 255);
	ui_circle(s, x + h / 2, y + h / 2, (int)(7 * k) + 1, C_GREEN, 255);
	ui_text(s, f, x + h / 2 + (int)(20 * k), y + h / 2 + ui_font_ascent(f) / 2 - (int)(3 * k), C_TEXT, 255, line);
}

void scr_toast(surf *s, const ui_state *st)
{
	int a = st->toast_alpha;
	if (!st->toast[0] || a <= 0) return;
	int big = s->h >= 1000;
	float k = s->h / 1080.0f;
	int f = big ? F_BODYB : F_TEXTB, fc = big ? F_TEXTB : F_SMALL;
	int h = (int)(68 * k), w = ui_text_w(f, st->toast) + h + (int)(44 * k);
	int x = (s->w - w) / 2, y = (int)(104 * k);   /* unter der Statistik-Leiste */
	ui_rrect(s, x, y, w, h, h / 2, C_PANEL, a * 235 / 255);
	ui_rrect_line(s, x, y, w, h, h / 2, big ? 2 : 1, C_GREEN, a * 200 / 255);
	ui_circle(s, x + h / 2, y + h / 2, (int)(17 * k) + 1, C_GREEN, a);
	ui_text_c(s, fc, x + h / 2, y + h / 2 + ui_font_ascent(fc) / 2 - 2, C_PANEL, a, "✓");
	ui_text(s, f, x + h / 2 + (int)(26 * k), y + h / 2 + ui_font_ascent(f) / 2 - (int)(3 * k), C_WHITE, a, st->toast);
}

void scr_status(surf *s, const ui_state *st, const char *line1, const char *line2, int busy, float phase)
{
	int cx = s->w / 2, cy = 610;
	if (busy) {
		ui_spinner(s, cx, cy, 38, 7, phase, C_BLUE);
	} else {
		ui_circle(s, cx, cy, 40, C_RED, 235);
		ui_text_c(s, F_TITLE, cx, cy + 15, C_WHITE, 255, "!");
	}
	ui_text_c(s, F_TITLE, cx, 720, C_WHITE, 255, line1);
	if (line2) ui_text_c(s, F_BODY, cx, 776, C_DIM, 255, line2);
	char info[96];
	snprintf(info, sizeof info, "%dp · %d fps · Qualität %s · Ton %s", st->res, st->fps,
	         scr_quality_name(st->quality), st->audio ? "an" : "aus");
	ui_text_r(s, F_TEXT, s->w - 60, 118, 0x6e74a0, 255, info);
	if (st->menu_open) scr_menu(s, st);
	scr_toast(s, st);
}
