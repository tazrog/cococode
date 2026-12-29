/* cocofuji.c -- the script-driven CoCo of server/coco_core.c with a DriveWire line: HDB-DOS's DWRead and DWWrite
 * go to a TCP port (test_coco.py's FujiNet).  DISKROM names the ROM.  A read with nothing coming times out as
 * the real one does, after a quarter of a second of CoCo time. */
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#include <poll.h>
#include <unistd.h>
#define main coco_script_main
#include "../server/coco_core.c"
#undef main
static int fd;
static void done(void) { PC = rd(S) << 8 | rd(S + 1); S += 2; }
static u16 in, in2, out; static int wrapped;       /* DWRead and DWWrite; in the Nano's FujiDOS they are inside a wrapper that changes the speed */
static void find(void) {
	in = rd2(0xd93f); out = rd2(0xd941);
	if (rd(in) == 0x7e) { in = rd2(in + 1); if (rd(in) == 0xbd) in = rd2(in + 1); wrapped = 1; }
	static const u8 sig[] = { 0x4f, 0x4a, 0x1f, 0xa9, 0x34, 0x5e };      /* the Nano's sectors come by a second, quicker one */
	for (int a = 0xe000; a < 0xfe00; a++) if (a != in && !memcmp(rom + a - 0x8000, sig, 6)) in2 = a;
}
static int line(void) {
	if (allram || PC < 0xc000 || PC >= 0xff00) return 0;
	if (!in) find();
	if (PC == in || (in2 && PC == in2)) {
		u16 sum = 0; int ok = 1;
		while (Y) { struct pollfd p = { fd, POLLIN, 0 }; u8 b; if (poll(&p, 1, 40) <= 0) { ok = 0; now += 250000; break; } if (read(fd, &b, 1) != 1) exit(4); wr(X++, b); sum += b; Y--; now += 180; }
		Y = sum; CC &= ~(C_ | Z_); if (ok) CC |= Z_; vsync = 1; done(); return 1;
	}
	if (PC == out) { if (wrapped) { ram[0xf9] = 0; ram[0xfa] = 0xfb; } static u8 b[65536]; int n = 0; while (Y) { b[n++] = rd(X++); Y--; } if (write(fd, b, n) != n) exit(4); now += 180. * n; CC &= ~C_; CC |= Z_; vsync = 1; done(); return 1; }
	return 0;
}
int main(int c, char **v) {
	struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons(atoi(getenv("DWPORT"))), .sin_addr.s_addr = htonl(INADDR_LOOPBACK) }; int one = 1;
	fd = socket(AF_INET, SOCK_STREAM, 0); setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one); if (connect(fd, (void *)&a, sizeof a)) { perror("DWPORT"); return 2; }
	setvbuf(stdout, NULL, _IOLBF, 0); hook = line; return coco_script_main(c, v);
}
