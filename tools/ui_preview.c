/* Rendert die Bildschirme der PS3-App am PC - mit genau demselben Code (ps3/source/ui.c, screens.c).
 * Wird von tools/render_ps3_ui.py gebaut und aufgerufen; Ein-/Ausgabe als rohe XRGB-Dateien.
 *
 *   ui_preview <bg.raw 1920x1080 XRGB> <ausgabe-ordner>
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ui.h"
#include "screens.h"

#define W 1920
#define H 1080

static u32 *load(const char *p)
{
	u32 *b = malloc(W * H * 4);
	FILE *f = fopen(p, "rb");
	if (!f || fread(b, 4, W * H, f) != W * H) { fprintf(stderr, "kann %s nicht lesen\n", p); exit(1); }
	fclose(f);
	return b;
}

static void save(const char *dir, const char *name, const surf *s)
{
	char p[512];
	snprintf(p, sizeof p, "%s/%s_%dx%d.raw", dir, name, s->w, s->h);
	FILE *f = fopen(p, "wb");
	fwrite(s->p, 4, s->w * s->h, f);
	fclose(f);
}

int main(int argc, char **argv)
{
	if (argc < 3) return 1;
	u32 *bg = load(argv[1]);
	u32 *buf = malloc(W * H * 4);
	surf s = { buf, W, H };
	ui_state st;
	memset(&st, 0, sizeof st);
	st.res = 1080; st.fps = 60; st.quality = 75; st.audio = 1; st.stats = 0;

	/* 1. Suche nach dem PC */
	memcpy(buf, bg, W * H * 4);
	scr_status(&s, &st, "Suche PC im Netzwerk …", "Läuft der PS3Stream-Server auf dem PC?", 1, 0.35f);
	save(argv[2], "status", &s);

	/* 2. Menue ueber dem Statusbild */
	memcpy(buf, bg, W * H * 4);
	st.menu_open = 1; st.menu_sel = 0;
	scr_status(&s, &st, "Verbinde mit GAMING-PC …", "Steam Big Picture startet automatisch auf dem PC", 1, 0.6f);
	save(argv[2], "menu", &s);

	/* 3. Stream-Ansicht (dunkler Hintergrund als Platzhalter fuer das PC-Bild) mit Einblendung + Statistik */
	for (int i = 0; i < W * H; i++) {
		u32 c = bg[i];
		buf[i] = (((c >> 16) & 255) / 2 << 16) | (((c >> 8) & 255) / 2 << 8) | ((c & 255) / 2);
	}
	st.menu_open = 0;
	snprintf(st.toast, sizeof st.toast, "Verbunden mit GAMING-PC");
	st.toast_alpha = 255;
	scr_stats(&s, "60 fps  ·  11.7 ms  ·  UI 0.4 ms  ·  1080p  ·  SPU×4  ·  verloren 0");
	scr_toast(&s, &st);
	save(argv[2], "overlay", &s);

	/* 4. Menue in 720p (kleinere Schriften) */
	surf s7 = { buf, 1280, 720 };
	for (int y = 0; y < 720; y++)
		for (int x = 0; x < 1280; x++) buf[y * 1280 + x] = bg[(y * 3 / 2) * W + x * 3 / 2];
	st.menu_open = 1; st.menu_sel = 3; st.toast[0] = 0;
	scr_menu(&s7, &st);
	save(argv[2], "menu720", &s7);
	return 0;
}
