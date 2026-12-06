#pragma once
/* Kleine 2D-Zeichenbibliothek fuer die Oberflaeche der PS3-App (CPU, XRGB8888).
 * Alle Funktionen zeichnen mit Kantenglaettung bzw. Alpha in eine Flaeche im Hauptspeicher,
 * die anschliessend vom RSX auf den Bildschirm skaliert wird. */
#include <ppu-types.h>
#include "font_ids.h"

typedef struct { u32 *p; int w, h; } surf;

/* Farben */
#define C_WHITE   0xffffff
#define C_TEXT    0xe9ebf8
#define C_DIM     0x9aa0c6
#define C_VIOLET  0x7c6cff
#define C_BLUE    0x5fb4ff
#define C_TE      0x3ddc97   /* TEdev-Gruen */
#define C_GREEN   0x3ddc84
#define C_RED     0xff5c7a
#define C_PANEL   0x0d1024
#define C_LINE    0x2a3160
#define C_PS_X    0x7fb2ff
#define C_PS_O    0xff6b6b
#define C_PS_T    0x4fd1a5
#define C_PS_S    0xff7fd0

void ui_rect(surf *s, int x, int y, int w, int h, u32 c);
void ui_blend(surf *s, int x, int y, int w, int h, u32 c, int a);
void ui_rrect(surf *s, int x, int y, int w, int h, int r, u32 c, int a);
void ui_rrect_line(surf *s, int x, int y, int w, int h, int r, int t, u32 c, int a);
void ui_circle(surf *s, int cx, int cy, int r, u32 c, int a);
void ui_hgrad(surf *s, int x, int y, int w, int h, u32 c0, u32 c1, int a);

/* Text (UTF-8, y = Grundlinie). ui_text gibt das x-Ende zurueck. */
int  ui_text(surf *s, int font, int x, int y, u32 c, int a, const char *t);
int  ui_text_w(int font, const char *t);
void ui_text_c(surf *s, int font, int cx, int y, u32 c, int a, const char *t);
void ui_text_r(surf *s, int font, int rx, int y, u32 c, int a, const char *t);
int  ui_font_ascent(int font);

/* TEdev-Logo (size 48 oder 72) */
void ui_logo(surf *s, int x, int y, int size, int a);

/* Bausteine */
void ui_toggle(surf *s, int x, int y, int h, int on, int a);
void ui_spinner(surf *s, int cx, int cy, int r, int dot, float phase, u32 c);
void ui_ps_button(surf *s, int font, int cx, int y, const char *sym, u32 c, int a);
