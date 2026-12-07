#pragma once
/* Must match server/ps3stream_server.py. All numbers are big-endian (PS3 native). */

#define PROTO_VERSION   1
#define PORT_DISCOVERY  48100
#define PORT_STREAM     48101
#define PORT_CLIENT     48102   /* UDP port on the PS3 side */
/* Frames arrive over TCP (the PS3 loses data with fast UDP):
 * the PS3 connects to PC:PORT_STREAM/TCP, per frame: len u32, frame u32, sendtime u32, frame data */
#define AUDIO_FRAMES    256

enum {
	T_DISC_REQ = 1, T_DISC_RESP = 2, T_HELLO = 3, T_INPUT = 4,
	/* 5 = formerly frames over UDP, no longer used */ T_AUDIO = 6, T_BYE = 7, T_ACK = 8, T_STAT = 9, T_CONFIG = 10,
};

/* button bits in the INPUT packet */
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

/* packet header: 'P','3',type,version */
typedef struct { char p, three; unsigned char type, version; } __attribute__((packed)) pkt_hdr;

typedef struct { pkt_hdr h; unsigned short w, hgt; unsigned char fps, quality, audio, pad; } __attribute__((packed)) pkt_hello;

typedef struct {
	pkt_hdr h; unsigned int seq, buttons;
	unsigned char lx, ly, rx, ry, l2, r2; unsigned short pad;
} __attribute__((packed)) pkt_input;

typedef struct { pkt_hdr h; unsigned int seq; } __attribute__((packed)) pkt_audio; /* + 256*2 s16 */

typedef struct { pkt_hdr h; unsigned int sendtime; } __attribute__((packed)) pkt_ack;

/* PC -> PS3: change settings live (benchmark / server overrides) */
typedef struct {
	pkt_hdr h; unsigned short w, hgt; unsigned char strips, spu, quality, fps;
} __attribute__((packed)) pkt_config;

/* A frame consists of 1-4 horizontal JPEG strips that the PS3 decodes in parallel.
 * frame data = frame_hdr + nstrips * strip_hdr + JPEG 0 + JPEG 1 + ... */
#define MAX_STRIPS 4
typedef struct { unsigned char nstrips, pad0; unsigned short pad1; } __attribute__((packed)) frame_hdr;
typedef struct { unsigned int size; unsigned short y, hgt; } __attribute__((packed)) strip_hdr;

/* PS3 -> PC, every second: diagnostic values (the server shows them with -v) */
typedef struct {
	pkt_hdr h;
	unsigned int video_pkts, frames_complete, frames_shown, decode_err, dropped, audio_pkts;
	int last_err;
	unsigned int decode_us, flags;   /* flags: bit 0 SPU, bits 8-15 main thread stage, bits 16-23 strips */
	unsigned int net_loops, net_errs, err_code, net_ok;
	int net_pool_kb, bind_port;
} __attribute__((packed)) pkt_stat;
