/* cocorun.c -- types a BASIC program into a real CoCo 2 (the ROMs, on an emulated 6809) and RUNs it.
 *
 *   cocorun ROMDIR SECONDS [ANSWER...] < program.bas
 *
 * Nothing is drawn and nobody is at the keyboard: INPUT gets the ANSWERs in turn (then stock ones), INKEY$ a
 * key now and then.  SECONDS is CoCo time; it runs some hundred times faster than that.  Prints:
 *   status ended|running|error|badline     running: still going when the time was up, as games are
 *   error CODE LINE                        as the ROM reported it: "error SN 40"
 *   inputs N        INPUTs and LINE INPUTs answered
 *   time SECONDS
 *   lines A B C...  the line numbers that were reached
 *   screen          and the 16 lines of the text screen
 */
#define main coco_script_main
#include "coco_core.c"
#undef main

static const char *ERR = "NFSNRGODFCOVOMULBSDD/0IDTMOSLSSTCNFDAODNIONOIEFMDSUFNEBRDFOBWPFNFSAEFOSEVFER";
static u8 seen[8192];
static const char *stock[] = { "5", "3", "1", "2", "Y", "10", "N", "4", "7", "100" };
static const char *keys = " Y1\r\x5e\n\x08\t5A";      /* space Y 1 ENTER up down left right 5 A */
static u8 disk0[161280];

static void blank_disk(void) {
	memset(disk0, 0xff, sizeof disk0); u8 *fat = disk0 + (17 * 18 + 1) * 256; memset(fat + 68, 0, 188);
	memset(fat + 17 * 256, 0xff, 0); dsk[0] = disk0; dlen[0] = sizeof disk0;
}
static void ret(void) { PC = rd(S) << 8 | rd(S + 1); S += 2; }

int main(int c, char **v) {
	if (c < 3) return 2;
	memset(rom, 0xff, sizeof rom);
	rfile(v[1], "extbas11.rom", rom, 8192); rfile(v[1], "bas13.rom", rom + 0x2000, 8192); rfile(v[1], "DECB11.ROM", rom + 0x4000, 8192);
	blank_disk();
	static char src[70000]; size_t n = fread(src, 1, sizeof src - 8, stdin); src[n] = 0;
	char *p = src; int typed = 0, inputs = 0, ki = 0; const char *ans = NULL; char err[8] = ""; int errline = -1;
	const char *status = "running"; double limit = 1e18, nextkey = 0; int started = 0, badline = 0;
	CC = I_ | F_; PC = rd2(0xfffe);
	while (now < limit) {
		int line = ram[0x68] << 8 | ram[0x69];
		if (started && line < 64000) seen[line >> 3] |= 1 << (line & 7);
		if (started == 2 && !allram && (PC == 0xac73 || PC == 0xac7c)) { status = "ended"; break; }
		if (PC == 0xa1b1 && !allram) {                   /* wait for a key, with the cursor */
			int k = 0;
			if (line == 0xffff || !started) {
				if (started == 2) { status = "ended"; break; }
				while (*p == '\n' && (p == src || p[-1] == '\n')) p++;
				if (*p) { k = *p++; if (k == '\n') k = 13; }
				else { static const char *run = "RUN\r"; k = run[typed++]; if (typed == 4) { started = 1; limit = now + atof(v[2]) * 1e6; nextkey = now + 1.5e6; } }
			} else {
				if (!ans || !*ans) { if (!ans) { ans = inputs + 3 < c ? v[3 + inputs] : stock[inputs % 10]; inputs++; } }
				if (*ans) k = *ans++; else { k = 13; ans = NULL; }
			}
			A = k; CC &= ~Z_; ret(); continue;
		}
		if (PC == 0xa1c1 && !allram && started) {        /* is a key down? */
			A = 0; CC |= Z_;
			if (line != 0xffff && now > nextkey) { A = keys[ki++ % 10]; if (A) CC &= ~Z_; nextkey = now + 4e5; }
			ret(); continue;
		}
		if (PC == 0xac46 && !allram) {                   /* the ROM's ?XX ERROR, code in B */
			if (B / 2 < 38) { err[0] = ERR[B & 0xfe]; err[1] = ERR[(B & 0xfe) + 1]; err[2] = 0; }
			errline = line; if (!started) badline = 1; status = started ? "error" : "badline"; break;
		}
		if (started == 1 && line != 0xffff) started = 2;
		run1();
	}
	printf("status %s\n", status); if (*err) printf("error %s %d\n", err, badline ? -1 : errline);
	printf("inputs %d\ntime %.1f\nlines", inputs, limit > 1e17 ? 0 : (now - (limit - atof(v[2]) * 1e6)) / 1e6);
	for (int i = 0; i < 64000; i++) if (seen[i >> 3] & 1 << (i & 7)) printf(" %d", i);
	puts("\nscreen"); show(); return 0;
}
