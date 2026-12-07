#pragma once
/* Screens of the PS3 app (menu, statistics, toast, status screen).
 * Kept apart from main.c so the same code can also render preview images on the PC
 * (tools/ui_preview.c). */
#include "ui.h"

#define MENU_ITEMS 6

typedef struct {
	int res, fps, quality, audio, stats;   /* current settings */
	int menu_open, menu_sel;
	char toast[96];                        /* toast at the top (empty = none) */
	int toast_alpha;                       /* 0..255 */
} ui_state;

const char *scr_quality_name(int quality);
void scr_menu(surf *s, const ui_state *st);
void scr_stats(surf *s, const char *line);
void scr_toast(surf *s, const ui_state *st);
/* status content (spinner/error mark, texts, info line) on a 1920x1080 background image */
void scr_status(surf *s, const ui_state *st, const char *line1, const char *line2, int busy, float phase);
