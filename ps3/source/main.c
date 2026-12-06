/*
 * PS3Stream - PC-Bildschirm (Steam Big Picture) auf der PS3 anzeigen, DualShock 3 an den PC.
 * Gegenstueck: server/ps3stream_server.py
 *
 * Aufbau (alles auf niedrige Latenz ausgelegt):
 *  - net_thread:   empfaengt UDP (Bild-Teilstuecke, Ton, Server-Suche), setzt JPEG-Bilder zusammen
 *                  und tauscht fertige Bilder lock-frei per Dreifachpuffer an den Hauptthread.
 *  - input_thread: fragt den Controller alle 4 ms ab und schickt Aenderungen sofort an den PC.
 *  - audio_thread: haelt den Tonpuffer der PS3 nur ~2 Bloecke (10 ms) voraus.
 *  - main:         dekodiert immer nur das NEUESTE fertige Bild direkt in den Bildspeicher und flippt.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <malloc.h>
#include <math.h>
#include <errno.h>

#include <ppu-asm.h>
#include <sys/thread.h>
#include <sys/sem.h>
#include <sys/systime.h>
#include <sysmodule/sysmodule.h>
#include <sysutil/sysutil.h>
#include <sysutil/video.h>
#include <rsx/rsx.h>
#include <io/pad.h>
#include <audio/audio.h>
#include <jpgdec/jpgdec.h>

#include <net/net.h>
#include <net/netctl.h>
#include <net/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>

#include "protocol.h"
#include "font.h"

#define APP_DIR      "/dev_hdd0/game/PSTM00001/USRDIR"
#define CB_SIZE      0x100000
#define HOST_SIZE    (32 * 1024 * 1024)
#define MAX_FRAME    (1024 * 1024)
#define AUDIO_RING   16

/* ------------------------------------------------------------------ Zustand */

static volatile int running = 1;
static int sock = -1;

/* Einstellungen (config.txt) */
static char cfg_server[64] = "";
static int cfg_fps = 60, cfg_quality = 75, cfg_audio = 1, cfg_res = 720, cfg_spu = 0;
static int cfg_tv = 0;                   /* Fernseher-Ausgabe: 0 = wie XMB, 720, 1080 */

/* Server */
static volatile int have_server = 0;
static struct sockaddr_in server_addr;
static char server_name[64] = "";

/* Bild: Dreifachpuffer zwischen Netz und Anzeige */
typedef struct {
	u8 *buf;
	u32 frame, size, sendtime;
} frame_slot;
static frame_slot slots[3];
static volatile u32 mid_slot = 1;      /* Bit 2 = "neues Bild liegt bereit" */
static u32 back_slot = 0, front_slot = 2;
static volatile u64 last_video_us = 0;
static volatile u32 frames_dropped = 0;
static volatile u32 stat_video_pkts = 0, stat_complete = 0, stat_audio_pkts = 0;
static u32 stat_shown = 0, stat_decode_err = 0, stat_decode_us = 0;
static s32 stat_last_err = 0;
static u32 bcast_addr = 0, my_addr = 0, my_mask = 0;
static void *net_pool = NULL;
static u32 net_pool_size = 0;
static volatile u32 net_loops = 0, net_errs = 0, net_last_errno = 0, net_bytes_ok = 0;
static s32 net_bind_rc = -999, net_bind_port = 0;
static volatile u32 main_stage = 0;
static volatile int cfg_pending = 0;
static pkt_config cfg_new;
static int cur_strips = 1;  /* 1 warte Flip, 2 jpg oeffnen, 3 Kopf, 4 Parameter, 5 dekodieren, 6 Blit, 7 Status */

/* Ton: Ringpuffer zwischen Netz und Tonausgabe */
static s16 audio_ring[AUDIO_RING][AUDIO_FRAMES * 2];
static volatile u32 audio_w = 0, audio_r = 0;

/* Anzeige */
static gcmContextData *context;
static u32 disp_w, disp_h, pitch;
static u32 tgt_w, tgt_h;            /* Flaeche, in die fill_rect/draw_text gerade zeichnen */
static u32 str_w, str_h, str_pitch; /* Stream-Aufloesung */
static u32 *srcbufs[2];             /* Dekodierziele im RSX-gemappten Hauptspeicher (Doppelpuffer) */
static u32 src_offs[2];
static int dec_idx = 0;
static int scaling = 0;
static u32 *fb[2];
static u32 fb_off[2];
static int cur_fb = 0, flip_pending = 0;
static u8 *host_mem = NULL;
static u8 orig_resolution = 0, changed_mode = 0;

/* Controller */
static volatile u32 cur_buttons = 0;
static volatile int show_stats = 0;
/* Menue */
#define MENU_ITEMS 6
static volatile int menu_open = 0, menu_sel = 0, settings_dirty = 0;

static u64 now_us(void) { return sysGetSystemTime(); }

/* ------------------------------------------------------------------ Einstellungen */

static void save_config(void)
{
	FILE *f = fopen(APP_DIR "/config.txt", "w");
	if (!f) return;
	fprintf(f,
	        "# PS3Stream Einstellungen (auch in der App: SELECT + R3)\n"
	        "# server = IP des PCs (leer = automatisch suchen)\n"
	        "server=%s\n"
	        "# Stream-Aufloesung: 720 oder 1080\n"
	        "res=%d\n"
	        "# Bildrate: 30 oder 60\n"
	        "fps=%d\n"
	        "# JPEG-Qualitaet 20-95 (Niedrig 60, Mittel 75, Hoch 90)\n"
	        "quality=%d\n"
	        "audio=%d\n"
	        "stats=%d\n"
	        "# Ausgabe an den Fernseher: auto (wie im XMB eingestellt), 720 oder 1080\n"
	        "tv=%s\n"
	        "# 1 = JPEG-Dekodierung mit SPU-Unterstuetzung\n"
	        "jpgspu=%d\n",
	        cfg_server, cfg_res, cfg_fps, cfg_quality, cfg_audio, show_stats,
	        cfg_tv == 1080 ? "1080" : cfg_tv == 720 ? "720" : "auto", cfg_spu);
	fclose(f);
}

static void load_config(void)
{
	FILE *f = fopen(APP_DIR "/config.txt", "r");
	if (!f) { save_config(); return; }
	char line[128];
	while (fgets(line, sizeof line, f)) {
		char *eq = strchr(line, '=');
		if (line[0] == '#' || !eq) continue;
		*eq = 0;
		char *k = line, *v = eq + 1;
		v[strcspn(v, "\r\n \t")] = 0;
		if (!strcmp(k, "server")) snprintf(cfg_server, sizeof cfg_server, "%s", v);
		else if (!strcmp(k, "fps")) cfg_fps = atoi(v);
		else if (!strcmp(k, "quality")) cfg_quality = atoi(v);
		else if (!strcmp(k, "audio")) cfg_audio = atoi(v);
		else if (!strcmp(k, "stats")) show_stats = atoi(v) ? 1 : 0;
		else if (!strcmp(k, "res")) cfg_res = atoi(v);
		else if (!strcmp(k, "tv")) cfg_tv = atoi(v);   /* "auto" -> 0 */
		else if (!strcmp(k, "jpgspu")) cfg_spu = atoi(v) ? 1 : 0;
	}
	fclose(f);
	cfg_fps = cfg_fps <= 30 ? 30 : 60;
	cfg_res = cfg_res >= 1080 ? 1080 : 720;
	if (cfg_quality < 20 || cfg_quality > 95) cfg_quality = 75;
	if (cfg_tv != 720 && cfg_tv != 1080) cfg_tv = 0;
	save_config();   /* alte Dateien auf das neue Format bringen */
}

static void res_size(int res, u32 *w, u32 *h)
{
	if (res >= 1080) { *w = 1920; *h = 1080; }
	else { *w = 1280; *h = 720; }
}

/* ------------------------------------------------------------------ Anzeige */

static void wait_flip(void)
{
	if (!flip_pending) return;
	while (gcmGetFlipStatus() != 0) usleep(100);
	gcmResetFlipStatus();
	flip_pending = 0;
}

static void do_flip(void)
{
	gcmSetFlip(context, cur_fb);
	rsxFlushBuffer(context);
	gcmSetWaitFlip(context);
	flip_pending = 1;
	cur_fb ^= 1;
}

static int pick_resolution(void)
{
	videoState state;
	videoGetState(0, 0, &state);
	orig_resolution = state.displayMode.resolution;
	if (!cfg_tv) return orig_resolution;     /* native Aufloesung wie im XMB (z. B. 1080p) */
	int want = cfg_tv == 1080 ? VIDEO_RESOLUTION_1080 : VIDEO_RESOLUTION_720;
	if (videoGetResolutionAvailability(VIDEO_PRIMARY, want, VIDEO_ASPECT_AUTO, 0) == 1)
		return want;
	return orig_resolution;
}

static void init_screen(void)
{
	void *host = memalign(1024 * 1024, HOST_SIZE);
	rsxInit(&context, CB_SIZE, HOST_SIZE, host);
	host_mem = (u8 *)host;

	int resid = pick_resolution();
	videoResolution res;
	videoGetResolution(resid, &res);

	videoConfiguration vc;
	memset(&vc, 0, sizeof vc);
	vc.resolution = resid;
	vc.format = VIDEO_BUFFER_FORMAT_XRGB;
	vc.pitch = res.width * 4;
	vc.aspect = VIDEO_ASPECT_AUTO;
	videoConfigure(0, &vc, NULL, 0);
	changed_mode = resid != orig_resolution;

	gcmSetFlipMode(GCM_FLIP_VSYNC);
	disp_w = res.width;
	disp_h = res.height;
	pitch = disp_w * 4;
	for (int i = 0; i < 2; i++) {
		fb[i] = (u32 *)rsxMemalign(64, pitch * disp_h);
		memset(fb[i], 0, pitch * disp_h);
		rsxAddressToOffset(fb[i], &fb_off[i]);
		gcmSetDisplayBuffer(i, fb_off[i], pitch, disp_w, disp_h);
	}
	gcmResetFlipStatus();
	tgt_w = disp_w; tgt_h = disp_h;

	res_size(cfg_res, &str_w, &str_h);
	if (str_w > disp_w) str_w = disp_w;
	if (str_h > disp_h) str_h = disp_h;
	str_pitch = str_w * 4;
	scaling = str_w != disp_w || str_h != disp_h;
	/* hinter dem Kommandopuffer (CB_SIZE) liegt noch genug gemappter Hauptspeicher */
	for (int i = 0; i < 2; i++) {
		/* 2 MB + i * 10 MB: max. 1920x1080x4 = 8,3 MB pro Puffer, alles innerhalb HOST_SIZE */
		srcbufs[i] = (u32 *)(host_mem + 2 * 1024 * 1024 + i * 10 * 1024 * 1024);
		memset(srcbufs[i], 0, str_pitch * str_h);
		rsxAddressToOffset(srcbufs[i], &src_offs[i]);
	}
}

/* RSX skaliert srcbufs[src] bilinear auf den ganzen Bildschirm (kostet die CPU nichts) */
static void blit_scaled(int target, int src)
{
	gcmTransferScale sc;
	gcmTransferSurface sf;
	memset(&sc, 0, sizeof sc);
	memset(&sf, 0, sizeof sf);
	sc.conversion = GCM_TRANSFER_CONVERSION_TRUNCATE;
	sc.format = GCM_TRANSFER_SCALE_FORMAT_X8R8G8B8;
	sc.operation = GCM_TRANSFER_OPERATION_SRCCOPY;
	sc.clipX = 0; sc.clipY = 0; sc.clipW = disp_w; sc.clipH = disp_h;
	sc.outX = 0; sc.outY = 0; sc.outW = disp_w; sc.outH = disp_h;
	sc.ratioX = rsxGetFixedSint32((float)str_w / (float)disp_w);
	sc.ratioY = rsxGetFixedSint32((float)str_h / (float)disp_h);
	sc.inW = str_w; sc.inH = str_h;
	sc.pitch = str_pitch;
	sc.origin = GCM_TRANSFER_ORIGIN_CORNER;
	sc.interp = GCM_TRANSFER_INTERPOLATOR_LINEAR;
	sc.offset = src_offs[src];
	sc.inX = 0; sc.inY = 0;
	sf.format = GCM_TRANSFER_SURFACE_FORMAT_A8R8G8B8;
	sf.pitch = pitch;
	sf.offset = fb_off[target];
	rsxSetTransferScaleMode(context, GCM_TRANSFER_MAIN_TO_LOCAL, GCM_TRANSFER_SURFACE);
	rsxSetTransferScaleSurface(context, &sc, &sf);
}

static void restore_screen(void)
{
	wait_flip();
	if (changed_mode) {
		videoResolution res;
		videoGetResolution(orig_resolution, &res);
		videoConfiguration vc;
		memset(&vc, 0, sizeof vc);
		vc.resolution = orig_resolution;
		vc.format = VIDEO_BUFFER_FORMAT_XRGB;
		vc.pitch = res.width * 4;
		vc.aspect = VIDEO_ASPECT_AUTO;
		videoConfigure(0, &vc, NULL, 0);
	}
}

static void fill_rect(u32 *dst, int x, int y, int w, int h, u32 color)
{
	if (x < 0) { w += x; x = 0; }
	if (y < 0) { h += y; y = 0; }
	if (x + w > (int)tgt_w) w = tgt_w - x;
	if (y + h > (int)tgt_h) h = tgt_h - y;
	for (int j = 0; j < h; j++) {
		u32 *p = dst + (y + j) * tgt_w + x;
		for (int i = 0; i < w; i++) p[i] = color;
	}
}

static void draw_text(u32 *dst, int x, int y, int scale, u32 color, const char *s)
{
	for (; *s; s++, x += (FONT_W - 3) * scale) {
		unsigned char c = (unsigned char)*s;
		if (c < 32 || c > 126) c = '?';
		const u16 *g = font_data[c - 32];
		for (int row = 0; row < FONT_H; row++) {
			u16 bits = g[row];
			if (!bits) continue;
			for (int col = 0; col < FONT_W; col++)
				if (bits & (0x8000 >> col))
					fill_rect(dst, x + col * scale, y + row * scale, scale, scale, color);
		}
	}
}

static int text_width(const char *s, int scale) { return strlen(s) * (FONT_W - 3) * scale; }

static void draw_center(u32 *dst, int y, int scale, u32 color, const char *s)
{
	draw_text(dst, (tgt_w - text_width(s, scale)) / 2, y, scale, color, s);
}

static void menu_value(int i, char *out, int n)
{
	switch (i) {
	case 0: snprintf(out, n, "< %dp >", cfg_res); break;
	case 1: snprintf(out, n, "< %d fps >", cfg_fps); break;
	case 2: snprintf(out, n, "< %s >", cfg_quality >= 85 ? "Hoch" : cfg_quality >= 70 ? "Mittel" : "Niedrig"); break;
	case 3: snprintf(out, n, "< %s >", cfg_audio ? "An" : "Aus"); break;
	case 4: snprintf(out, n, "< %s >", show_stats ? "An" : "Aus"); break;
	default: out[0] = 0;
	}
}

/* Menue mittig in die aktuelle Flaeche (tgt_w x tgt_h) zeichnen */
static void draw_menu(u32 *d)
{
	static const char *labels[MENU_ITEMS] = {
		"Aufloesung", "Bildrate", "Qualitaet", "Ton", "Statistik", "PS3Stream beenden"
	};
	int sc = tgt_h >= 1000 ? 2 : 1;
	int cw = (FONT_W - 3) * sc, lh = (FONT_H + 10) * sc;
	int bw = 36 * cw, bh = lh * (MENU_ITEMS + 3);
	int x0 = ((int)tgt_w - bw) / 2, y0 = ((int)tgt_h - bh) / 2;
	fill_rect(d, x0 - 3 * sc, y0 - 3 * sc, bw + 6 * sc, bh + 6 * sc, 0x66b3ff);
	fill_rect(d, x0, y0, bw, bh, 0x101828);
	draw_text(d, x0 + cw, y0 + 6 * sc, sc, 0x66b3ff, "Einstellungen");
	int y = y0 + lh + 8 * sc;
	char v[32];
	for (int i = 0; i < MENU_ITEMS; i++, y += lh) {
		if (i == menu_sel) fill_rect(d, x0 + cw / 2, y - 3 * sc, bw - cw, lh - 4 * sc, 0x2a4a7a);
		draw_text(d, x0 + cw, y, sc, i == MENU_ITEMS - 1 ? 0xff8080 : 0xffffff, labels[i]);
		menu_value(i, v, sizeof v);
		draw_text(d, x0 + bw - cw - text_width(v, sc), y, sc, 0xffe080, v);
	}
	draw_text(d, x0 + cw, y + 6 * sc, sc, 0x8090a0, "Links/Rechts aendern, O schliessen");
}

/* Statusbildschirm, solange kein Bild vom PC kommt */
static void draw_status(const char *line1, const char *line2)
{
	wait_flip();
	u32 *d = fb[cur_fb];
	tgt_w = disp_w; tgt_h = disp_h;
	float k = disp_h / 720.0f;
	int s1 = k >= 1.4f ? 3 : 2, s2 = k >= 1.4f ? 2 : 1;
	for (u32 y = 0; y < disp_h; y++) {           /* dunkler Verlauf */
		u32 v = 16 + y * 24 / disp_h;
		u32 c = (v << 16) | (v << 8) | (v + 10);
		u32 *p = d + y * disp_w;
		for (u32 x = 0; x < disp_w; x++) p[x] = c;
	}
	int y = disp_h / 4;
	draw_center(d, y, s1 + 1, 0x66b3ff, "PS3Stream");
	y += FONT_H * (s1 + 1) + 30 * k;
	draw_center(d, y, s1, 0xffffff, line1);
	y += FONT_H * s1 + 12 * k;
	if (line2) draw_center(d, y, s2, 0xb0b0b0, line2);

	int by = disp_h - (FONT_H * s2 + 8) * 4 - 30 * k;
	const char *help[] = {
		"SELECT + Dreieck  =  Steam-Taste (Guide)",
		"SELECT + R3       =  Einstellungen",
		"SELECT + START + L1 + R1  =  Beenden",
	};
	for (int i = 0; i < 3; i++, by += FONT_H * s2 + 8)
		draw_center(d, by, s2, 0x8090a0, help[i]);
	if (menu_open) draw_menu(d);
	do_flip();
}

/* ------------------------------------------------------------------ JPEG */

/* Je Streifen ein eigener Decoder; Streifen 1..n-1 laufen in eigenen PPU-Threads
 * (die PPU hat 2 Hardware-Threads) bzw. mit SPU-Unterstuetzung auf den SPUs. */
static s32 jpg_h[MAX_STRIPS] = { -1, -1, -1, -1 };
static int jpg_h_spu = -1;

static void *jpg_malloc(u32 size, void *arg) { (void)arg; return malloc(size); }
static void jpg_free(void *ptr, void *arg) { (void)arg; free(ptr); }

static int jpg_create(s32 *h, int spu)
{
	jpgDecThreadInParam in;
	jpgDecThreadOutParam out;
	jpgCbCtrlMalloc fm = jpg_malloc;
	jpgCbCtrlFree ff = jpg_free;
	memset(&in, 0, sizeof in);
	in.spu_enable = spu ? JPGDEC_SPU_THREAD_ENABLE : JPGDEC_SPU_THREAD_DISABLE;
	in.ppu_prio = 512;
	in.spu_prio = 200;
	in.malloc_func = (jpgCbCtrlMalloc)__get_opd32(fm);
	in.free_func = (jpgCbCtrlFree)__get_opd32(ff);
	return jpgDecCreate(h, &in, &out);
}

/* Decoder (neu) anlegen, nur wenn sich der SPU-Modus aendert. Nur aufrufen, wenn nichts dekodiert. */
static void jpg_setup(int spu)
{
	if (jpg_h_spu == spu) return;
	for (int i = 0; i < MAX_STRIPS; i++)
		if (jpg_h[i] >= 0) { jpgDecDestroy(jpg_h[i]); jpg_h[i] = -1; }
	for (int i = 0; i < MAX_STRIPS; i++) {
		if (jpg_create(&jpg_h[i], spu) != 0) {
			if (spu) { jpg_h_spu = -1; jpg_setup(0); return; }  /* SPU geht nicht -> PPU */
			jpg_h[i] = -1;
		}
	}
	jpg_h_spu = spu;
	cfg_spu = spu;
}

/* Ein JPEG in dst (Zeilenabstand stride Pixel, Platz fuer dw x dh) dekodieren */
static int jpg_decode(s32 h, const u8 *data, u32 size, u32 *dst, u32 dw, u32 dh, u32 stride)
{
	jpgDecSource src;
	jpgDecOpnInfo oi;
	jpgDecInfo info;
	jpgDecInParam ip;
	jpgDecOutParam op;
	jpgDecDataCtrlParam dc;
	jpgDecDataInfo di;
	s32 sub;
	if (h < 0) return -20;
	memset(&src, 0, sizeof src);
	src.stream_sel = JPGDEC_BUFFER;
	src.stream_ptr = (void *)data;
	src.stream_size = size;
	src.spu_enable = jpg_h_spu == 1 ? JPGDEC_SPU_THREAD_ENABLE : JPGDEC_SPU_THREAD_DISABLE;
	int ret = jpgDecOpen(h, &sub, &src, &oi);
	if (ret) return ret;
	ret = jpgDecReadHeader(h, sub, &info);
	if (!ret && (info.width > dw || info.height > dh)) ret = -2;
	if (!ret) {
		memset(&ip, 0, sizeof ip);
		ip.down_scale = 1;
		ip.quality_mode = JPGDEC_FAST;
		ip.output_mode = JPGDEC_TOP_TO_BOTTOM;
		ip.color_space = JPGDEC_ARGB;
		ip.alpha = 0xff;
		ret = jpgDecSetParameter(h, sub, &ip, &op);
	}
	if (!ret) {
		u32 ox = (dw - op.width) / 2;
		dc.output_bytes_per_line = stride * 4;
		ret = jpgDecDecodeData(h, sub, (u8 *)(dst + ox), &dc, &di);
		if (!ret && di.decode_status != JPGDEC_STATUS_FINISH) ret = -3;
	}
	jpgDecClose(h, sub);
	return ret;
}

typedef struct {
	sys_sem_t go, done;
	sys_ppu_thread_t th;
	int idx, ret;
	const u8 *data;
	u32 size, *dst, dw, dh, stride;
} strip_job;
static strip_job jobs[MAX_STRIPS];

static void strip_worker(void *arg)
{
	strip_job *j = (strip_job *)arg;
	while (running) {
		if (sysSemWait(j->go, 200000) != 0) continue;
		if (!running) break;
		j->ret = jpg_decode(jpg_h[j->idx], j->data, j->size, j->dst, j->dw, j->dh, j->stride);
		sysSemPost(j->done, 1);
	}
	sysThreadExit(0);
}

static void strips_init(void)
{
	sys_sem_attr_t a;
	memset(&a, 0, sizeof a);
	a.attr_protocol = SYS_SEM_ATTR_PROTOCOL;
	a.attr_pshared = SYS_SEM_ATTR_PSHARED;
	for (int i = 1; i < MAX_STRIPS; i++) {
		jobs[i].idx = i;
		sysSemCreate(&jobs[i].go, &a, 0, 1);
		sysSemCreate(&jobs[i].done, &a, 0, 1);
		sysThreadCreate(&jobs[i].th, strip_worker, &jobs[i], 1000, 0x10000, THREAD_JOINABLE, "strip");
	}
}

/* Ganzes Bild (1-4 Streifen) nach dst (str_w x str_h) dekodieren */
static int decode_frame(const u8 *buf, u32 size, u32 *dst)
{
	if (size < sizeof(frame_hdr) + sizeof(strip_hdr)) return -10;
	const frame_hdr *fh = (const frame_hdr *)buf;
	u32 n = fh->nstrips;
	if (n < 1 || n > MAX_STRIPS) return -11;
	const strip_hdr *sh = (const strip_hdr *)(buf + sizeof(frame_hdr));
	u32 off = sizeof(frame_hdr) + n * sizeof(strip_hdr);
	const u8 *part[MAX_STRIPS];
	for (u32 i = 0; i < n; i++) {
		if (off + sh[i].size > size || sh[i].y + sh[i].hgt > str_h) return -12;
		part[i] = buf + off;
		off += sh[i].size;
	}
	if (n == 1) {
		/* einzelnes Bild: vertikal zentrieren (z. B. kurz nach einem Aufloesungswechsel) */
		u32 hh = sh[0].hgt ? sh[0].hgt : str_h;
		u32 oy = hh < str_h ? (str_h - hh) / 2 : 0;
		return jpg_decode(jpg_h[0], part[0], sh[0].size, dst + oy * str_w, str_w, str_h - oy, str_w);
	}
	for (u32 i = 1; i < n; i++) {
		strip_job *j = &jobs[i];
		j->data = part[i]; j->size = sh[i].size;
		j->dst = dst + sh[i].y * str_w; j->dw = str_w; j->dh = sh[i].hgt; j->stride = str_w;
		j->ret = -30;
		sysSemPost(j->go, 1);
	}
	int ret = jpg_decode(jpg_h[0], part[0], sh[0].size, dst + sh[0].y * str_w, str_w, sh[0].hgt, str_w);
	for (u32 i = 1; i < n; i++) {
		if (sysSemWait(jobs[i].done, 500000) != 0) { if (!ret) ret = -31; continue; }
		if (!ret && jobs[i].ret) ret = jobs[i].ret;
	}
	return ret;
}

/* ------------------------------------------------------------------ Netz */

static void send_pkt(const void *p, int len)
{
	if (have_server)
		sendto(sock, p, len, 0, (struct sockaddr *)&server_addr, sizeof server_addr);
}

static void set_hdr(pkt_hdr *h, int type)
{
	h->p = 'P'; h->three = '3'; h->type = type; h->version = PROTO_VERSION;
}

static void send_hello(void)
{
	pkt_hello p;
	set_hdr(&p.h, T_HELLO);
	p.w = str_w; p.hgt = str_h;
	p.fps = cfg_fps; p.quality = cfg_quality; p.audio = cfg_audio; p.pad = 0;
	send_pkt(&p, sizeof p);
}

static void send_disc_to(u32 addr)
{
	pkt_hdr h;
	struct sockaddr_in a;
	set_hdr(&h, T_DISC_REQ);
	memset(&a, 0, sizeof a);
	a.sin_family = AF_INET;
	a.sin_port = htons(PORT_DISCOVERY);
	a.sin_addr.s_addr = addr;
	sendto(sock, &h, sizeof h, 0, (struct sockaddr *)&a, sizeof a);
}

/* Broadcast (global + Subnetz); falls das nicht durchkommt, alle Adressen im Subnetz einzeln fragen */
static void send_discovery(int round)
{
	send_disc_to(htonl(INADDR_BROADCAST));
	if (bcast_addr) send_disc_to(bcast_addr);
	if (round >= 2 && my_addr && my_mask) {
		u32 net = ntohl(my_addr) & ntohl(my_mask);
		u32 hosts = ~ntohl(my_mask);
		if (hosts > 1024) hosts = 1024;
		for (u32 i = 1; i < hosts; i++) {
			u32 ip = net | i;
			if (htonl(ip) != my_addr) send_disc_to(htonl(ip));
			if ((i & 63) == 0) usleep(1000);
		}
	}
}

static void get_own_address(void)
{
	union net_ctl_info info;
	struct in_addr a;
	if (netCtlInit() < 0) return;
	if (netCtlGetInfo(NET_CTL_INFO_IP_ADDRESS, &info) == 0 && inet_aton(info.ip_address, &a)) my_addr = a.s_addr;
	if (netCtlGetInfo(NET_CTL_INFO_NETMASK, &info) == 0 && inet_aton(info.netmask, &a)) my_mask = a.s_addr;
	if (my_addr && my_mask) bcast_addr = my_addr | ~my_mask;
}

static void send_stat(void)
{
	pkt_stat p;
	set_hdr(&p.h, T_STAT);
	p.video_pkts = stat_video_pkts;
	p.frames_complete = stat_complete;
	p.frames_shown = stat_shown;
	p.decode_err = stat_decode_err;
	p.dropped = frames_dropped;
	p.audio_pkts = stat_audio_pkts;
	p.last_err = stat_last_err;
	p.decode_us = stat_decode_us;
	p.flags = (cfg_spu ? 1 : 0) | (main_stage << 8) | ((u32)cur_strips << 16);
	p.net_loops = net_loops; p.net_errs = net_errs; p.err_code = net_last_errno; p.net_ok = net_bytes_ok;
	p.net_pool_kb = net_pool_size / 1024; p.bind_port = net_bind_port;
	send_pkt(&p, sizeof p);
}

static void on_audio(const u8 *pkt, int len)
{
	stat_audio_pkts++;
	if (!cfg_audio) return;
	if (len < (int)(sizeof(pkt_audio) + AUDIO_FRAMES * 4)) return;
	u32 w = audio_w, r = audio_r;
	if (w - r >= AUDIO_RING) return; /* voll -> neuere Bloecke verwerfen waere schlechter, aber Ueberlauf vermeiden */
	memcpy(audio_ring[w % AUDIO_RING], pkt + sizeof(pkt_audio), AUDIO_FRAMES * 4);
	__sync_synchronize();
	audio_w = w + 1;
}

static void net_thread(void *arg)
{
	(void)arg;
	static u8 buf[65536 + 64];   /* grosse Datagramme: ein recvfrom pro ~60 KB statt pro 1,4 KB */
	while (running) {
		struct sockaddr_in from;
		socklen_t fl = sizeof from;
		int n = recvfrom(sock, buf, sizeof buf, 0, (struct sockaddr *)&from, &fl);
		net_loops++;
		if (n < 0) { net_errs++; net_last_errno = net_errno; usleep(1000); continue; }
		net_bytes_ok++;
		if (n < 4 || buf[0] != 'P' || buf[1] != '3') continue;
		switch (buf[2]) {
		case T_AUDIO:
			if (have_server) on_audio(buf, n);
			break;
		case T_CONFIG:
			if (n >= (int)sizeof(pkt_config) && !cfg_pending) {
				memcpy(&cfg_new, buf, sizeof cfg_new);
				__sync_synchronize();
				cfg_pending = 1;
			}
			break;
		case T_DISC_RESP:
			if (!have_server && n >= 8) {
				int l = n - 8 < 63 ? n - 8 : 63;
				memcpy(server_name, buf + 8, l);
				server_name[l] = 0;
				memset(&server_addr, 0, sizeof server_addr);
				server_addr.sin_family = AF_INET;
				server_addr.sin_port = htons(PORT_STREAM);
				memcpy(&server_addr.sin_addr.s_addr, buf + 4, 4);
				__sync_synchronize();
				have_server = 1;
			}
			break;
		}
	}
	sysThreadExit(0);
}

/* ------------------------------------------------------------------ Bilder per TCP */

#ifndef TCP_NODELAY
#define TCP_NODELAY 1
#endif
static volatile int video_sock = -1;
static volatile int tcp_connected = 0;

static int recv_all(int s, u8 *dst, u32 n)
{
	u32 got = 0;
	while (got < n) {
		int r = recv(s, dst + got, n - got, 0);
		if (r <= 0) return -1;
		got += r;
		net_loops++;
	}
	return 0;
}

static void video_thread(void *arg)
{
	(void)arg;
	u8 hb[12];
	while (running) {
		if (!have_server) { usleep(100000); continue; }
		int s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
		if (s < 0) { net_errs++; net_last_errno = net_errno; usleep(500000); continue; }
		int rcv = 512 * 1024, one = 1;
		setsockopt(s, SOL_SOCKET, SO_RCVBUF, &rcv, sizeof rcv);
		setsockopt(s, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
		struct sockaddr_in a = server_addr;
		a.sin_port = htons(PORT_STREAM);
		if (connect(s, (struct sockaddr *)&a, sizeof a) < 0) {
			net_errs++; net_last_errno = net_errno;
			close(s); usleep(500000); continue;
		}
		video_sock = s;
		tcp_connected = 1;
		while (running) {
			if (recv_all(s, hb, 12) < 0) break;
			u32 len = *(u32 *)hb, frame = *(u32 *)(hb + 4), st = *(u32 *)(hb + 8);
			if (len > MAX_FRAME) break;
			frame_slot *sl = &slots[back_slot];
			if (recv_all(s, sl->buf, len) < 0) break;
			sl->size = len; sl->frame = frame; sl->sendtime = st;
			stat_video_pkts++;
			net_bytes_ok += len;
			/* fertig -> mit dem mittleren Puffer tauschen; Hauptthread nimmt immer das neueste */
			__sync_synchronize();
			u32 old = __sync_lock_test_and_set(&mid_slot, back_slot | 4);
			if (old & 4) frames_dropped++;   /* vorheriges wurde nie angezeigt (PS3 zu langsam) */
			back_slot = old & 3;
			last_video_us = now_us();
			stat_complete++;
		}
		tcp_connected = 0;
		video_sock = -1;
		close(s);
		usleep(200000);
	}
	sysThreadExit(0);
}

/* PSL1GHTs netInitialize() gibt dem Netzwerk nur 128 KB fuer ALLE Socket-Puffer -> Paketverlust,
 * ENOBUFS und ~2 MB/s Obergrenze. Deshalb selbst mit grossem Speicherpool initialisieren. */
static int net_start(void)
{
	if (sysModuleLoad(SYSMODULE_NET) < 0) return -1;
	static const u32 sizes[] = { 2 * 1024 * 1024, 1024 * 1024, 768 * 1024, 512 * 1024, 256 * 1024 };
	for (int i = 0; i < 5; i++) {
		net_pool = memalign(128, sizes[i]);
		if (!net_pool) continue;
		netInitParam p;
		memset(&p, 0, sizeof p);
		p.memory = (u32)(u64)net_pool;
		p.memory_size = sizes[i];
		p.flags = 0;
		if (netInitializeNetworkEx(&p) == 0) {
			/* manche Groessen werden angenommen, danach geht aber socket() nicht -> pruefen */
			int t = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
			if (t >= 0) { close(t); net_pool_size = sizes[i]; return 0; }
			netFinalizeNetwork();
		}
		free(net_pool);
		net_pool = NULL;
	}
	return netInitialize() < 0 ? -1 : 0;   /* Notfall: Standard (128 KB) */
}

static int net_init(void)
{
	if (net_start() < 0) return -1;
	sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
	if (sock < 0) return -2;
	int on = 1, rcv = 256 * 1024;
	setsockopt(sock, SOL_SOCKET, SO_BROADCAST, &on, sizeof on);
	setsockopt(sock, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
	setsockopt(sock, SOL_SOCKET, SO_RCVBUF, &rcv, sizeof rcv);
	struct sockaddr_in a;
	/* fester Port: an Port 0 gebundene UDP-Sockets empfangen auf der PS3 nichts */
	for (int port = PORT_CLIENT; port < PORT_CLIENT + 10; port++) {
		memset(&a, 0, sizeof a);
		a.sin_family = AF_INET;
		a.sin_port = htons(port);
		a.sin_addr.s_addr = htonl(INADDR_ANY);
		net_bind_rc = bind(sock, (struct sockaddr *)&a, sizeof a);
		if (net_bind_rc == 0) { net_bind_port = port; break; }
	}
	if (net_bind_rc != 0) return -3;

	if (cfg_server[0]) {
		memset(&server_addr, 0, sizeof server_addr);
		server_addr.sin_family = AF_INET;
		server_addr.sin_port = htons(PORT_STREAM);
		if (inet_aton(cfg_server, &server_addr.sin_addr)) {
			snprintf(server_name, sizeof server_name, "%s", cfg_server);
			have_server = 1;
		}
	}
	return 0;
}

/* ------------------------------------------------------------------ Controller */

static void input_thread(void *arg)
{
	(void)arg;
	padInfo info;
	padData pd;
	int press_set[MAX_PADS] = { 0 };
	u32 seq = 0, last_sent_buttons = 0xffffffff;
	u8 st[6] = { 128, 128, 128, 128, 0, 0 }, last_st[6] = { 0 };
	u32 buttons = 0, raw = 0;
	u64 last_send = 0, quit_since = 0, last_stat_in = 0;
	u32 prev_raw = 0, suppress = 0;

	while (running) {
		ioPadGetInfo(&info);
		int port = -1;
		for (int i = 0; i < MAX_PADS; i++)
			if (info.status[i]) { port = i; break; }
		if (port >= 0) {
			if (!press_set[port]) { ioPadSetPressMode(port, PAD_PRESS_MODE_ON); press_set[port] = 1; }
			if (ioPadGetData(port, &pd) == 0 && pd.len > 0) {   /* len 0 = keine Aenderung */
				raw = 0;
				if (pd.BTN_UP) raw |= B_UP;
				if (pd.BTN_DOWN) raw |= B_DOWN;
				if (pd.BTN_LEFT) raw |= B_LEFT;
				if (pd.BTN_RIGHT) raw |= B_RIGHT;
				if (pd.BTN_CROSS) raw |= B_CROSS;
				if (pd.BTN_CIRCLE) raw |= B_CIRCLE;
				if (pd.BTN_SQUARE) raw |= B_SQUARE;
				if (pd.BTN_TRIANGLE) raw |= B_TRIANGLE;
				if (pd.BTN_L1) raw |= B_L1;
				if (pd.BTN_R1) raw |= B_R1;
				if (pd.BTN_L3) raw |= B_L3;
				if (pd.BTN_R3) raw |= B_R3;
				if (pd.BTN_START) raw |= B_START;
				if (pd.BTN_SELECT) raw |= B_SELECT;
				st[0] = pd.ANA_L_H; st[1] = pd.ANA_L_V;
				st[2] = pd.ANA_R_H; st[3] = pd.ANA_R_V;
				/* Druckwerte, falls vorhanden, sonst digital */
				st[4] = pd.PRE_L2 ? (pd.PRE_L2 > 255 ? 255 : pd.PRE_L2) : (pd.BTN_L2 ? 255 : 0);
				st[5] = pd.PRE_R2 ? (pd.PRE_R2 > 255 ? 255 : pd.PRE_R2) : (pd.BTN_R2 ? 255 : 0);
			}
		}

		/* Menue: SELECT + R3 oeffnen; solange offen geht nichts an den PC */
		/* raw = echter Controller-Zustand (bleibt erhalten, ioPadGetData meldet nur Aenderungen),
		 * eff/sst = was an den PC geht. raw darf hier NIE veraendert werden, sonst erscheint
		 * eine gehaltene Taste beim naechsten Stick-Wackler als neuer Druck (Menue springt durch). */
		u32 real_raw = raw, eff = raw;
		u8 sst[6];
		memcpy(sst, st, 6);
		u32 pressed = raw & ~prev_raw;
		int was_open = menu_open;
		if ((raw & B_SELECT) && (pressed & B_R3)) {
			menu_open = !menu_open;
			pressed = 0;
		}
		if (menu_open) {
			int ch = 0;
			if (pressed & B_UP) menu_sel = (menu_sel + MENU_ITEMS - 1) % MENU_ITEMS;
			if (pressed & B_DOWN) menu_sel = (menu_sel + 1) % MENU_ITEMS;
			if (pressed & (B_RIGHT | B_CROSS)) ch = 1;
			if (pressed & B_LEFT) ch = -1;
			if (pressed & B_CIRCLE) menu_open = 0;
			if (ch) {
				switch (menu_sel) {
				case 0: cfg_res = cfg_res == 1080 ? 720 : 1080; break;
				case 1: cfg_fps = cfg_fps == 60 ? 30 : 60; break;
				case 2: {
					static const int q[3] = { 60, 75, 90 };
					int k = cfg_quality >= 85 ? 2 : cfg_quality >= 70 ? 1 : 0;
					k = (k + 3 + ch) % 3;
					cfg_quality = q[k];
					break;
				}
				case 3: cfg_audio = !cfg_audio; break;
				case 4: show_stats = !show_stats; break;
				case 5: if (pressed & B_CROSS) running = 0; break;
				}
				if (menu_sel < 5) settings_dirty = 1;
			}
			eff = 0;
			sst[0] = sst[1] = sst[2] = sst[3] = 128; sst[4] = sst[5] = 0;
		}
		/* Tasten, die beim Schliessen des Menues gedrueckt waren, erst nach dem Loslassen weitergeben */
		if (was_open && !menu_open) suppress = real_raw;
		suppress &= real_raw;
		eff &= ~suppress;

		/* Sonderkombinationen mit SELECT */
		buttons = eff;
		if (eff & B_SELECT) {
			if (eff & B_TRIANGLE) buttons = (eff & ~(B_SELECT | B_TRIANGLE)) | B_GUIDE;
			if (eff & B_R3) buttons &= ~(B_SELECT | B_R3);
			if (pressed & B_L3) { show_stats ^= 1; settings_dirty = 1; }
			if ((eff & (B_START | B_L1 | B_R1)) == (B_START | B_L1 | B_R1)) {
				if (!quit_since) quit_since = now_us();
				else if (now_us() - quit_since > 700000) running = 0;
			} else quit_since = 0;
		} else quit_since = 0;
		prev_raw = real_raw;
		cur_buttons = eff;

		u64 t = now_us();
		if (buttons != last_sent_buttons || memcmp(sst, last_st, 6) || t - last_send > 50000) {
			pkt_input p;
			set_hdr(&p.h, T_INPUT);
			p.seq = ++seq;
			p.buttons = buttons;
			p.lx = sst[0]; p.ly = sst[1]; p.rx = sst[2]; p.ry = sst[3]; p.l2 = sst[4]; p.r2 = sst[5];
			p.pad = 0;
			send_pkt(&p, sizeof p);
			last_sent_buttons = buttons;
			memcpy(last_st, sst, 6);
			last_send = t;
		}
		if (t - last_stat_in > 1000000) { send_stat(); last_stat_in = t; }
		usleep(4000);
	}
	sysThreadExit(0);
}

/* ------------------------------------------------------------------ Ton */

static void audio_thread(void *arg)
{
	(void)arg;
	audioPortParam pp;
	audioPortConfig cfg;
	u32 port;
	sys_event_queue_t q;
	sys_ipc_key_t key;
	sys_event_t ev;

	if (audioInit() != 0) sysThreadExit(0);
	pp.numChannels = AUDIO_PORT_2CH;
	pp.numBlocks = AUDIO_BLOCK_8;
	pp.attrib = 0;
	pp.level = 1.0f;
	if (audioPortOpen(&pp, &port) != 0) { audioQuit(); sysThreadExit(0); }
	audioGetPortConfig(port, &cfg);
	audioCreateNotifyEventQueue(&q, &key);
	audioSetNotifyEventQueue(key);
	sysEventQueueDrain(q);
	float *base = (float *)(u64)cfg.audioDataStart;
	memset(base, 0, AUDIO_BLOCK_8 * 2 * AUDIO_BLOCK_SAMPLES * sizeof(float));
	audioPortStart(port);

	int primed = 0;
	while (running) {
		if (sysEventQueueReceive(q, &ev, 20000) != 0) continue;
		u64 rd = *(volatile u64 *)(u64)cfg.readIndex;
		/* nur 2 Bloecke vor dem Lesezeiger schreiben = ca. 10 ms Hardware-Latenz */
		float *dst = base + ((rd + 2) % AUDIO_BLOCK_8) * 2 * AUDIO_BLOCK_SAMPLES;
		u32 avail = audio_w - audio_r;
		/* zu viel Rueckstand (Netz-Stau) -> aufholen, damit der Ton nicht nachhinkt */
		if (avail > 6) { audio_r = audio_w - 2; avail = 2; }
		if (!primed && avail >= 2) primed = 1;
		if (primed && avail > 0) {
			const s16 *src = audio_ring[audio_r % AUDIO_RING];
			for (int i = 0; i < AUDIO_FRAMES * 2; i++) dst[i] = src[i] * (1.0f / 32768.0f);
			__sync_synchronize();
			audio_r++;
		} else {
			if (primed && avail == 0) primed = 0; /* Puffer leer -> kurz neu fuellen lassen */
			memset(dst, 0, 2 * AUDIO_BLOCK_SAMPLES * sizeof(float));
		}
	}
	audioPortStop(port);
	audioRemoveNotifyEventQueue(key);
	audioPortClose(port);
	sysEventQueueDestroy(q, 0);
	audioQuit();
	sysThreadExit(0);
}

/* ------------------------------------------------------------------ sysutil */

static void sysutil_cb(u64 status, u64 param, void *usr)
{
	(void)param; (void)usr;
	if (status == SYSUTIL_EXIT_GAME) running = 0;
}

/* ------------------------------------------------------------------ main */

int main(int argc, char **argv)
{
	(void)argc; (void)argv;
	sysModuleLoad(SYSMODULE_FS);
	sysModuleLoad(SYSMODULE_JPGDEC);
	sysUtilRegisterCallback(SYSUTIL_EVENT_SLOT0, sysutil_cb, NULL);
	ioPadInit(7);
	load_config();
	init_screen();
	draw_status("Starte ...", NULL);

	for (int i = 0; i < 3; i++) slots[i].buf = memalign(128, MAX_FRAME);
	jpg_setup(cfg_spu);
	strips_init();

	int nr = net_init();
	if (nr < 0) {
		char msg[64];
		snprintf(msg, sizeof msg, "Netzwerkfehler (%d)", nr);
		while (running) { draw_status(msg, "Ist die PS3 mit dem Netzwerk verbunden?"); sysUtilCheckCallback(); usleep(200000); }
	}

	if (nr == 0) get_own_address();

	sys_ppu_thread_t t_net, t_in, t_audio = 0, t_video;
	sysThreadCreate(&t_net, net_thread, NULL, 400, 0x10000, THREAD_JOINABLE, "net");
	sysThreadCreate(&t_video, video_thread, NULL, 400, 0x10000, THREAD_JOINABLE, "video");
	sysThreadCreate(&t_in, input_thread, NULL, 800, 0x10000, THREAD_JOINABLE, "input");
	sysThreadCreate(&t_audio, audio_thread, NULL, 700, 0x10000, THREAD_JOINABLE, "audio");

	u64 last_hello = 0, last_disc = 0, last_status = 0, last_menu_draw = 0;
	int disc_round = 0;
	u32 shown = 0, fps_count = 0, decode_us_sum = 0, decode_err = 0;
	u64 fps_t0 = now_us();
	char stat_line[96] = "";

	while (running) {
		sysUtilCheckCallback();
		u64 t = now_us();

		if (!have_server) {
			if (t - last_disc > 1000000) { send_discovery(disc_round++); last_disc = t; }
			if (t - last_status > 250000) {
				draw_status("Suche PC im Netzwerk ...", "Laeuft ps3stream_server auf dem PC?");
				last_status = t;
			}
			usleep(5000);
			continue;
		}
		if (t - last_hello > 1000000) { send_hello(); last_hello = t; }

		if (settings_dirty) {
			settings_dirty = 0;
			u32 w, h;
			res_size(cfg_res, &w, &h);
			if (w > disp_w) w = disp_w;
			if (h > disp_h) h = disp_h;
			if (w != str_w || h != str_h) {
				wait_flip();
				str_w = w; str_h = h; str_pitch = w * 4;
				scaling = str_w != disp_w || str_h != disp_h;
				for (int i = 0; i < 2; i++) memset(srcbufs[i], 0, str_pitch * str_h);
			}
			save_config();
			send_hello();
			last_hello = t;
		}

		if (cfg_pending) {
			/* Einstellungen vom PC uebernehmen (zwischen zwei Bildern, kein Decoder aktiv) */
			u32 w = cfg_new.w & ~1u, h = cfg_new.hgt & ~1u;
			if (w > disp_w) w = disp_w;
			if (h > disp_h) h = disp_h;
			if (w >= 160 && h >= 90 && (w != str_w || h != str_h)) {
				wait_flip();
				str_w = w; str_h = h; str_pitch = w * 4;
				scaling = str_w != disp_w || str_h != disp_h;
				for (int i = 0; i < 2; i++) memset(srcbufs[i], 0, str_pitch * str_h);
			}
			if (cfg_new.spu <= 1) jpg_setup(cfg_new.spu);
			if (cfg_new.strips >= 1 && cfg_new.strips <= MAX_STRIPS) cur_strips = cfg_new.strips;
			if (cfg_new.quality >= 20 && cfg_new.quality <= 95) cfg_quality = cfg_new.quality;
			if (cfg_new.fps >= 10 && cfg_new.fps <= 60) cfg_fps = cfg_new.fps;
			__sync_synchronize();
			cfg_pending = 0;
			send_hello();
			last_hello = t;
		}

		if (mid_slot & 4) {
			u32 old = __sync_lock_test_and_set(&mid_slot, front_slot);
			front_slot = old & 3;
			__sync_synchronize();
			frame_slot *s = &slots[front_slot];
			/* Doppelpuffer: Dekodieren laeuft, waehrend der RSX noch auf den Bildwechsel wartet.
			 * Puffer dec_idx wurde zuletzt vor zwei Bildern geblittet; der Blit ist sicher fertig,
			 * weil vor dem letzten Blit auf den vorletzten Flip gewartet wurde. */
			u32 *dst = srcbufs[dec_idx];
			tgt_w = str_w; tgt_h = str_h;
			u64 t0 = now_us();
			main_stage = 5;
			int r = decode_frame(s->buf, s->size, dst);
			u32 dt = now_us() - t0;
			if (r != 0) {
				stat_last_err = r;
				decode_err++;
			}
			if (r == 0) {
				/* Bestaetigung fuer die Latenzmessung am PC */
				pkt_ack a;
				set_hdr(&a.h, T_ACK);
				a.sendtime = s->sendtime;
				send_pkt(&a, sizeof a);
				if (show_stats) {
					fill_rect(dst, 8, 8, text_width(stat_line, 1) + 16, FONT_H + 8, 0x000000);
					draw_text(dst, 16, 12, 1, 0x00ff80, stat_line);
				}
				if (menu_open) { draw_menu(dst); last_menu_draw = t; }
				main_stage = 1;
				wait_flip();                  /* Zielpuffer darf nicht gerade angezeigt werden */
				main_stage = 6;
				blit_scaled(cur_fb, dec_idx);
				do_flip();
				dec_idx ^= 1;
				main_stage = 0;
				shown++; fps_count++; decode_us_sum += dt;
				stat_shown = shown; stat_decode_us = dt;
			}
			stat_decode_err = decode_err;

			if (t - fps_t0 >= 1000000) {
				snprintf(stat_line, sizeof stat_line, "%ux%u  %u fps  Dekodieren %.1f ms  verloren %u  Fehler %u  %s x%d",
				         str_w, str_h, fps_count, fps_count ? decode_us_sum / 1000.0f / fps_count : 0.0f,
				         frames_dropped, decode_err, cfg_spu ? "SPU" : "PPU", cur_strips);
				fps_count = 0; decode_us_sum = 0; fps_t0 = t;
			}
			continue;
		}

		/* Menue offen, aber gerade kein neues Bild: letztes Bild mit Menue neu zeigen */
		if (menu_open && shown && t - last_menu_draw > 80000 && t - last_video_us < 2000000) {
			wait_flip();
			int last = dec_idx ^ 1;
			tgt_w = str_w; tgt_h = str_h;
			draw_menu(srcbufs[last]);
			blit_scaled(cur_fb, last);
			do_flip();
			last_menu_draw = t;
		}

		/* noch kein Bild oder Verbindung weg */
		if (t - last_video_us > 2000000 && t - last_status > 250000) {
			char l1[96];
			snprintf(l1, sizeof l1, shown ? "Verbindung unterbrochen - %s" : "Verbinde mit %s ...", server_name);
			main_stage = 7;
			draw_status(l1, "Steam Big Picture startet automatisch auf dem PC");
			main_stage = 0;
			last_status = t;
		}
		usleep(500);
	}

	/* Aufraeumen */
	pkt_hdr bye;
	set_hdr(&bye, T_BYE);
	send_pkt(&bye, sizeof bye);
	u64 rv;
	sysThreadJoin(t_in, &rv);
	if (sock >= 0) { shutdown(sock, SHUT_RDWR); close(sock); sock = -1; }
	if (video_sock >= 0) shutdown(video_sock, SHUT_RDWR);
	sysThreadJoin(t_video, &rv);
	sysThreadJoin(t_net, &rv);
	if (t_audio) sysThreadJoin(t_audio, &rv);
	if (sock >= 0) close(sock);
	if (net_pool) { netFinalizeNetwork(); free(net_pool); net_pool = NULL; sysModuleUnload(SYSMODULE_NET); }
	else netDeinitialize();
	for (int i = 1; i < MAX_STRIPS; i++) { sysSemPost(jobs[i].go, 1); sysThreadJoin(jobs[i].th, &rv); }
	for (int i = 0; i < MAX_STRIPS; i++) if (jpg_h[i] >= 0) jpgDecDestroy(jpg_h[i]);
	restore_screen();
	sysUtilUnregisterCallback(SYSUTIL_EVENT_SLOT0);
	sysModuleUnload(SYSMODULE_JPGDEC);
	sysModuleUnload(SYSMODULE_FS);
	return 0;
}
