#pragma once
/* Bildschirme der PS3-App (Menue, Statistik, Einblendung, Statusbild).
 * Getrennt von main.c, damit derselbe Code auch am PC Vorschaubilder rendern kann
 * (tools/ui_preview.c). */
#include "ui.h"

#define MENU_ITEMS 6

typedef struct {
	int res, fps, quality, audio, stats;   /* aktuelle Einstellungen */
	int menu_open, menu_sel;
	char toast[96];                        /* Einblendung oben (leer = keine) */
	int toast_alpha;                       /* 0..255 */
} ui_state;

const char *scr_quality_name(int quality);
void scr_menu(surf *s, const ui_state *st);
void scr_stats(surf *s, const char *line);
void scr_toast(surf *s, const ui_state *st);
/* Statusinhalt (Kreisel/Fehlerzeichen, Texte, Infozeile) auf ein 1920x1080-Hintergrundbild */
void scr_status(surf *s, const ui_state *st, const char *line1, const char *line2, int busy, float phase);
