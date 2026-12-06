#pragma once
/* Muss zu server/ps3stream_server.py passen. Alle Zahlen Big-Endian (PS3-nativ). */

#define PROTO_VERSION   1
#define PORT_DISCOVERY  48100
#define PORT_STREAM     48101
#define PORT_CLIENT     48102   /* PS3-seitiger UDP-Port */
/* Bilder kommen per TCP (die PS3 verliert bei schnellem UDP Daten):
 * PS3 verbindet sich zu PC:PORT_STREAM/TCP, je Bild: len u32, frame u32, sendtime u32, Bilddaten */
#define AUDIO_FRAMES    256

enum {
	T_DISC_REQ = 1, T_DISC_RESP = 2, T_HELLO = 3, T_INPUT = 4,
	/* 5 = frueher Bild per UDP, nicht mehr benutzt */ T_AUDIO = 6, T_BYE = 7, T_ACK = 8, T_STAT = 9, T_CONFIG = 10,
};

/* Tastenbits im INPUT-Paket */
#define B_UP        (1u << 0)
#define B_DOWN      (1u << 1)
#define B_LEFT      (1u << 2)
#define B_RIGHT     (1u << 3)
#define B_CROSS     (1u << 4)
#define B_CIRCLE    (1u << 5)
#define B_SQUARE    (1u << 6)
#define B_TRIANGLE  (1u << 7)
#define B_L1        (1u << 8)
#define B_R1        (1u << 9)
#define B_L3        (1u << 10)
#define B_R3        (1u << 11)
#define B_START     (1u << 12)
#define B_SELECT    (1u << 13)
#define B_GUIDE     (1u << 14)

/* Paketkopf: 'P','3',typ,version */
typedef struct { char p, three; unsigned char type, version; } __attribute__((packed)) pkt_hdr;

typedef struct { pkt_hdr h; unsigned short w, hgt; unsigned char fps, quality, audio, pad; } __attribute__((packed)) pkt_hello;

typedef struct {
	pkt_hdr h; unsigned int seq, buttons;
	unsigned char lx, ly, rx, ry, l2, r2; unsigned short pad;
} __attribute__((packed)) pkt_input;

typedef struct { pkt_hdr h; unsigned int seq; } __attribute__((packed)) pkt_audio; /* + 256*2 s16 */

typedef struct { pkt_hdr h; unsigned int sendtime; } __attribute__((packed)) pkt_ack;

/* PC -> PS3: Einstellungen live umschalten (Benchmark / Server-Vorgaben) */
typedef struct {
	pkt_hdr h; unsigned short w, hgt; unsigned char strips, spu, quality, fps;
} __attribute__((packed)) pkt_config;

/* Ein Bild besteht aus 1-4 waagerechten JPEG-Streifen, die die PS3 parallel dekodiert.
 * Bilddaten = frame_hdr + nstrips * strip_hdr + JPEG 0 + JPEG 1 + ... */
#define MAX_STRIPS 4
typedef struct { unsigned char nstrips, pad0; unsigned short pad1; } __attribute__((packed)) frame_hdr;
typedef struct { unsigned int size; unsigned short y, hgt; } __attribute__((packed)) strip_hdr;

/* PS3 -> PC, jede Sekunde: Diagnosewerte (Server zeigt sie mit -v an) */
typedef struct {
	pkt_hdr h;
	unsigned int video_pkts, frames_complete, frames_shown, decode_err, dropped, audio_pkts;
	int last_err;
	unsigned int decode_us, flags;   /* flags: Bit0 SPU, Bit8-15 Hauptthread-Stufe, Bit16-23 Streifen */
	unsigned int net_loops, net_errs, err_code, net_ok;
	int net_pool_kb, bind_port;
} __attribute__((packed)) pkt_stat;
