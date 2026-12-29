/*
 * COCOCODE - tell a Tandy Color Computer 2 what BASIC program you want
 *
 * The CoCo's half: screen, keyboard, disk.  The model, the program being worked
 * on and the testing are on a PC (server/cococode.py), reached through FujiNet
 * over plain HTTP.  Screen, line editor and the DriveWire part come from AICHAT.
 *
 * POST /ask sends what was typed and gets a job number; GET /r/<job>/<offset>
 * is then asked again and again and gives the answer as it is written.  In it
 * 0x01 starts program text, shown exactly, 0x02 ends it, 0x03 asks for a pause
 * after each screenful, 0x04 ends the answer.
 * /SAVE fetches the program with GET /f/<offset>, a granule at a time, with a
 * checksum, and writes it with the disk ROM's DSKCON, so it goes to whatever
 * the ROM calls a drive: FujiNet's slots, a floppy, an SD card.
 */

#include <cmoc.h>
#include <coco.h>
#include "hirestxt.h"
#include "fujinet.h"
#include "config.h"         /* made by the Makefile: BRIDGE_HOST */

#define COLS            42
#define ROWS            24
#define PAGE_LINES      21
#define SCREEN_ADDR     ((byte *) 0x0E00)
#define INPUT_MAX       240         /* longest thing typed; a BASIC line */
#define READ_CHUNK      128
#define POST_CHUNK      128
#define HOST_MAX        40
#define URL_MAX         80
#define ID_MAX          10
#define GRAN            2304        /* bytes in a granule               */

#define CODE_ON         0x01
#define CODE_OFF        0x02
#define PAGING          0x03        /* -- more -- after each screenful  */
#define EOT             0x04

#define K_BREAK  3
#define K_LEFT   8
#define K_ENTER  13
#define K_CLEAR  12
#define K_UP     94
#define K_SLEFT  21

#define ASK_OK         0
#define ASK_CANCELLED  0xFE
#define ASK_GARBLED    0xFD

static const char *url;
static char bridgeHost[HOST_MAX + 1];
static char urlBuf[URL_MAX];
static char jobId[ID_MAX + 1];
static byte jobIdLen;
static word rxOffset;               /* answer bytes received so far     */
static BOOL sawEOT;
static BOOL inCode;                 /* program text: show it as it is   */

static char input[INPUT_MAX + 1];
static char lastQuestion[INPUT_MAX + 1];
static BOOL prefilled;              /* /EDIT put a line into input      */

static byte rxBuf[READ_CHUNK];
static byte txBuf[POST_CHUNK];
static byte txLen;
static byte txErr;

static byte fileBuf[GRAN + 3];      /* flag, checksum, a granule        */
static word fileLen;
static byte sec[256];               /* directory sectors, verifying     */
static byte fat[256];
static byte ent[32];                /* the directory entry              */
static byte entSec, entPos;         /* and its place                    */
static char fname[12];              /* NAME____BAS                      */
static byte drive;

/* word-wrap printer */
static char wordBuf[COLS + 1];
static byte wordLen;
static byte col;
static BOOL pendingSpace;
static byte newlineRun;
static byte linesShown;
static BOOL outputStopped;
static BOOL paging;                 /* else it scrolls as it is written */
static BOOL breakHit;

static void putStr(const char *s)
{
    while (*s)
        writeChar((byte) *s++);
}

static void label(const char *s)
{
    setInverseVideoMode(TRUE);
    putStr(s);
    setInverseVideoMode(FALSE);
    writeChar(' ');
}

static void newLineIfNeeded(void)
{
    if (getCursorColumn() != 0)
        writeChar('\n');
}

static void showTitle(void)
{
    clrscr();
    setInverseVideoMode(TRUE);
    putStr("  COCOCODE - BASIC written to order       ");
    setInverseVideoMode(FALSE);
    newLineIfNeeded();
}

static void showHelp(void)
{
    putStr("Say what program you want, then what to\nchange. A numbered line goes straight in.\n");
    putStr("/LIST /TEST /FIX /UNDO /NEW /EDIT line\n");
    putStr("/SAVE name  /LOAD name  /DIR  /HELP  /QUIT\n");
    putStr("PC: ");
    putStr(bridgeHost);
    putStr("  (/HOST ip:port)\n");
}

/* ------------------------------------------------------------------ */
/* Word-wrapping, paging output                                        */
/* ------------------------------------------------------------------ */

static void resetPrinter(void)
{
    wordLen = 0;
    col = getCursorColumn();
    pendingSpace = FALSE;
    newlineRun = 2;                 /* swallow leading blank lines     */
    linesShown = 0;
    outputStopped = FALSE;
    inCode = FALSE;
    paging = FALSE;
    breakHit = FALSE;
}

static void morePrompt(void)
{
    byte k;

    setInverseVideoMode(TRUE);
    putStr("-- more --");
    setInverseVideoMode(FALSE);
    k = waitKeyBlinkingCursor();
    writeChar('\r');
    clrtoeol();
    linesShown = 0;
    if (k == K_BREAK)
        outputStopped = TRUE;
}

static void printerNewline(void)
{
    writeChar('\n');
    col = 0;
    pendingSpace = FALSE;
    if (inkey() == K_BREAK)
    {
        breakHit = TRUE;
        outputStopped = TRUE;
    }
    else if (++linesShown >= PAGE_LINES && paging)
        morePrompt();
}

static void flushWord(void)
{
    byte i;
    byte need;

    if (wordLen == 0)
        return;
    need = wordLen + (pendingSpace ? 1 : 0);
    if ((word) col + need > COLS)
        printerNewline();
    else if (pendingSpace)
    {
        writeChar(' ');
        ++col;
    }
    pendingSpace = FALSE;
    for (i = 0; i < wordLen; ++i)
        writeChar((byte) wordBuf[i]);
    col += wordLen;
    wordLen = 0;
}

/* Final stage: a displayable ISO-8859-1 character, ' ' or '\n'. */
static void wrapChar(char c)
{
    if (outputStopped)
        return;

    if (c == '\n')
    {
        flushWord();
        if (newlineRun < 2)
        {
            printerNewline();
            ++newlineRun;
        }
        return;
    }

    if (c == ' ')
    {
        flushWord();
        if (col > 0)
            pendingSpace = TRUE;
        return;
    }

    newlineRun = 0;
    wordBuf[wordLen++] = c;
    if (wordLen >= COLS)            /* very long word: hard split       */
    {
        if (col > 0)
            printerNewline();
        flushWord();
    }
}

/* Program text: every space counts, lines are cut at the edge. */
static void codeChar(char c)
{
    if (outputStopped)
        return;
    if (c == '\n')
    {
        printerNewline();
        return;
    }
    if (col >= COLS)
    {
        printerNewline();
        if (outputStopped)
            return;
    }
    writeChar((byte) c);
    ++col;
}

static void rxByte(byte b)
{
    if (b == CODE_ON || b == CODE_OFF)
    {
        flushWord();
        if (col > 0)
            printerNewline();
        inCode = (b == CODE_ON);
        newlineRun = 1;
        return;
    }
    if (b == PAGING)
    {
        paging = TRUE;
        return;
    }
    if (b == '\t')
        b = ' ';
    if (b < 32 && b != '\n')
        return;
    if (inCode)
        codeChar((char) b);
    else
        wrapChar((char) b);
}

/* ------------------------------------------------------------------ */
/* Sending                                                             */
/* ------------------------------------------------------------------ */

static void txFlush(void)
{
    if (txLen && !txErr)
        txErr = network_write(url, txBuf, txLen);
    txLen = 0;
}

static void txByte(byte b)
{
    txBuf[txLen++] = b;
    if (txLen == POST_CHUNK)
        txFlush();
}

static void txRaw(const char *s)
{
    while (*s)
        txByte((byte) *s++);
}

static const char hexDigits[] = "0123456789ABCDEF";

static void explainError(byte err)
{
    newLineIfNeeded();
    label("ERR");
    switch (err)
    {
    case FN_ERR_NOT_CONNECTED:
        putStr("Can't reach the PC at ");
        putStr(bridgeHost);
        putStr(".\nIs server/start.sh running? (/HOST)");
        break;
    case FN_ERR_CLIENT:
        putStr("The PC refused that.");
        break;
    case FN_ERR_SERVER:
        putStr("Server error on the PC. UP, ENTER retries.");
        break;
    case FN_ERR_NOT_FOUND:
        putStr("The PC lost the answer (restarted?).\nUP, ENTER asks again.");
        break;
    case ASK_GARBLED:
        putStr("Garbled on the way. Please try again.");
        break;
    case ASK_CANCELLED:
        putStr("Stopped.");
        break;
    case 255:
        putStr("FujiNet not responding. Is it on?");
        break;
    default:
        putStr("FujiNet error ");
        writeDecWord(err);
        break;
    }
    writeChar('\n');
}

static const char spinChars[] = "|/-\\";
static byte spin;
static word lastTick;

static void spinner(void)
{
    if ((word) (getTimer() - lastTick) >= 10)
    {
        lastTick = getTimer();
        writeChar('\b');
        writeChar((byte) spinChars[spin++ & 3]);
    }
}

/*
 * Swallow whatever FujiNet sends until the line has been quiet for about a
 * second (DWRead times out after about 1/4 s), so the next command starts
 * on a clean DriveWire line.
 * Returns FALSE if BREAK was pressed.
 */
static BOOL waitForQuietBus(BOOL showSpinner)
{
    byte b;
    byte quiet = 0;
    BOOL heard = FALSE;

    for (;;)
    {
        if (showSpinner && inkey() == K_BREAK)
            return FALSE;
        if (showSpinner)
            spinner();
        if (dwread(&b, 1))
        {
            heard = TRUE;
            quiet = 0;
        }
        else if (++quiet >= (heard ? 4 : 8))
            return TRUE;
    }
}

/* ------------------------------------------------------------------ */
/* Patient DriveWire status/read for N1:                               */
/*                                                                     */
/* fujinet-lib's status/read re-send a 2-byte "ready?" probe every     */
/* DWRead timeout (~1/4 s) while FujiNet is busy. The first status     */
/* after a POST keeps FujiNet busy for the whole HTTPS exchange (5-20  */
/* s), so dozens of probes pile up; FujiNet then answers them all in   */
/* one burst, and on the bit-banger (no receive buffer) part of that   */
/* burst is lost while the CoCo transmits, misaligning everything      */
/* after. These versions probe only every ~2 s while waiting, and      */
/* drain the line after a slow wait, so replies stay aligned.          */
/* ------------------------------------------------------------------ */

#define NET_UNIT       1            /* "N1:"                           */
#define DW_OP_FUJI     0xE3
#define DW_OP_READY    0xE2
#define PROBE_TRIES    8            /* DWRead timeouts per probe       */

static byte dwCmd[5];

/* Wait until FujiNet answers a ready probe. FALSE if BREAK pressed. */
static BOOL fujiReady(BOOL showSpinner)
{
    byte b;
    byte tries;
    BOOL slow = FALSE;

    for (;;)
    {
        dwCmd[0] = DW_OP_READY;
        dwCmd[1] = 0;
        dwwrite(dwCmd, 2);
        for (tries = 0; tries < PROBE_TRIES; ++tries)
        {
            if (dwread(&b, 1))
            {
                if (slow)           /* earlier probes may answer too    */
                    waitForQuietBus(FALSE);
                return TRUE;
            }
            slow = TRUE;
            if (inkey() == K_BREAK)
                return FALSE;
            if (showSpinner)
                spinner();
        }
    }
}

/* Send a 5-byte N: command, then fetch its len-byte response into buf.
   Returns 0, ASK_CANCELLED, or FN_ERR_GENERAL if the response was short. */
static byte fujiCommand(byte op, word len, byte *buf, BOOL showSpinner)
{
    if (!fujiReady(showSpinner))
        return ASK_CANCELLED;
    dwCmd[0] = DW_OP_FUJI;
    dwCmd[1] = NET_UNIT;
    dwCmd[2] = op;
    dwCmd[3] = (byte) (len >> 8);
    dwCmd[4] = (byte) len;
    if (op == 'S')
        dwCmd[3] = dwCmd[4] = 0;
    dwwrite(dwCmd, 5);

    /* FujiNet may now be busy for a long time (the HTTPS request). */
    if (!fujiReady(showSpinner))
        return ASK_CANCELLED;
    dwCmd[0] = DW_OP_FUJI;
    dwCmd[1] = NET_UNIT;
    dwCmd[2] = 1;                   /* "send me the response"           */
    dwCmd[3] = (byte) (len >> 8);
    dwCmd[4] = (byte) len;
    dwwrite(dwCmd, 5);
    if (!dwread(buf, len))
    {
        waitForQuietBus(FALSE);
        return FN_ERR_GENERAL;
    }
    return 0;
}

static byte statusBuf[4];

static byte fujiStatus(word *bw, byte *conn, byte *err, BOOL showSpinner)
{
    byte r = fujiCommand('S', 4, statusBuf, showSpinner);
    if (r)
        return r;
    *bw = ((word) statusBuf[0] << 8) | statusBuf[1];
    *conn = statusBuf[2];
    *err = statusBuf[3];
    return 0;
}

/* ------------------------------------------------------------------ */
/* HTTP requests                                                       */
/* ------------------------------------------------------------------ */

#define SINK_TEXT  0                /* show it                          */
#define SINK_ID    1                /* a job number                     */
#define SINK_FILE  2                /* into fileBuf                     */
#define SINK_INPUT 3                /* into the line editor             */

static BOOL gotText;

static void urlAdd(const char *s)
{
    word n = (word) strlen(urlBuf);
    while (*s && n < URL_MAX - 1)
        urlBuf[n++] = *s++;
    urlBuf[n] = '\0';
}

static void urlAddNum(word v)
{
    char digits[6];
    byte i = 5;
    digits[5] = '\0';
    do
    {
        digits[--i] = (char) ('0' + v % 10);
        v /= 10;
    } while (v);
    urlAdd(digits + i);
}

static void bridgeUrl(const char *path)
{
    strcpy(urlBuf, "N1:HTTP://");
    urlAdd(bridgeHost);
    urlAdd(path);
    url = urlBuf;
}

static byte netError(void)
{
    return fn_network_error >= 128 ? fn_network_error : 255;
}

/* Open url for a POST; the caller sends the body and calls endPost(). */
static byte beginPost(void)
{
    byte r;

    txLen = 0;
    txErr = 0;
    if (network_open(url, OPEN_MODE_HTTP_POST, OPEN_TRANS_NONE))
        return netError();
    r = network_http_start_add_headers(url);
    if (!r) r = network_http_add_header(url, "Content-Type: text/plain");
    if (!r) r = network_http_end_add_headers(url);
    if (!r) r = network_http_set_channel_mode(url, HTTP_CHAN_POST_DATA);
    if (r)
    {
        r = netError();
        network_close(url);
    }
    return r;
}

static byte endPost(void)
{
    byte r;

    txFlush();
    r = txErr;
    if (!r) r = network_http_set_channel_mode(url, HTTP_CHAN_BODY);
    if (r)
    {
        r = netError();
        network_close(url);
    }
    return r;
}

static byte openGet(void)
{
    if (network_open(url, OPEN_MODE_HTTP_GET, OPEN_TRANS_NONE))
        return netError();
    return 0;
}

static void takeByte(byte b, byte sink)
{
    if (sink == SINK_FILE)
    {
        if (fileLen < GRAN + 3)
            fileBuf[fileLen++] = b;
        return;
    }
    if (sink == SINK_ID)
    {
        if (b >= '0' && b <= '9' && jobIdLen < ID_MAX)
        {
            jobId[jobIdLen++] = (char) b;
            jobId[jobIdLen] = '\0';
        }
        return;
    }
    if (sawEOT)
        return;
    if (b == EOT)
    {
        sawEOT = TRUE;
        return;
    }
    ++rxOffset;
    if (sink == SINK_INPUT)
    {
        word n = (word) strlen(input);
        if (b >= 32 && b < 127 && n < INPUT_MAX)
        {
            input[n] = (char) b;
            input[n + 1] = '\0';
        }
        return;
    }
    if (!gotText)
    {
        gotText = TRUE;
        writeChar('\b');            /* remove spinner                  */
        writeChar(' ');
        writeChar('\b');
        col = getCursorColumn();
    }
    rxByte(b);
}

/*
 * Read the open request's whole body. The first status is what makes
 * FujiNet perform the request, so it can take a while: no time limit,
 * BREAK cancels. Returns 0, ASK_CANCELLED or a FujiNet error code.
 */
static byte readBody(byte sink)
{
    byte r;
    byte n;
    byte i;
    word bw;
    byte conn;
    byte nerr;
    BOOL any = FALSE;

    for (;;)
    {
        if (inkey() == K_BREAK)
            return ASK_CANCELLED;

        r = fujiStatus(&bw, &conn, &nerr, !gotText);
        if (r == ASK_CANCELLED)
            return r;
        if (r)
            continue;               /* short reply: line resynced, retry */
        /* HTTP errors (401/402/404/429/5xx...) show up as a status error. */
        if (!any && nerr >= 128 && nerr != FN_ERR_EOF && nerr != FN_ERR_TIMEOUT)
            return nerr;
        if (bw > 0)
        {
            n = bw > READ_CHUNK ? READ_CHUNK : (byte) bw;
            r = fujiCommand('R', (word) n, rxBuf, !gotText);
            if (r == ASK_CANCELLED)
                return r;
            if (r)
                return ASK_GARBLED; /* those bytes are lost: ask anew   */
            any = TRUE;
            for (i = 0; i < n; ++i)
                takeByte(rxBuf[i], sink);
            if (outputStopped)
                return 0;
            continue;
        }
        if (nerr == FN_ERR_EOF)
            return 0;               /* whole body received              */
        if (nerr >= 128 && nerr != FN_ERR_TIMEOUT)
            return nerr;
        if (!conn && any)
            return 0;
        if (!gotText)
            spinner();
    }
}

static void startSpin(void)
{
    writeChar(' ');
    spin = 0;
    lastTick = getTimer();
    gotText = FALSE;
}

static void endSpin(void)
{
    writeChar('\b');
    writeChar(' ');
    writeChar('\b');
}

/* GET url into sink, up to 4 times if the line garbles it. */
static byte getUrl(byte sink)
{
    byte r;
    byte tries = 4;

    do
    {
        fileLen = 0;
        r = openGet();
        if (!r)
        {
            r = readBody(sink);
            network_close(url);
        }
    } while (r == ASK_GARBLED && --tries);
    return r;
}

/* Follow job jobId to its end. */
static byte follow(byte sink)
{
    byte r = 0;

    rxOffset = 0;
    sawEOT = FALSE;
    while (!r && !sawEOT && !outputStopped)
    {
        bridgeUrl("/r/");
        urlAdd(jobId);
        urlAdd("/");
        urlAddNum(rxOffset);
        r = getUrl(sink);
    }
    if (breakHit && !paging)
        r = ASK_CANCELLED;
    if (r == ASK_CANCELLED || outputStopped)
    {
        waitForQuietBus(FALSE);
        if (r == ASK_CANCELLED)     /* tell the PC to stop writing      */
        {
            bridgeUrl("/x/");
            urlAdd(jobId);
            if (!openGet())
            {
                word bw;
                byte conn, err;

                /* FujiNet makes the request only when asked its status  */
                if (fujiStatus(&bw, &conn, &err, FALSE))
                    waitForQuietBus(FALSE);
                network_close(url);
            }
        }
    }
    return r;
}

/* Send text, show (or keep) what comes back. */
static byte ask(const char *text, byte sink)
{
    byte r;

    label("AI");
    resetPrinter();
    startSpin();
    sawEOT = FALSE;
    bridgeUrl("/ask");
    jobIdLen = 0;
    jobId[0] = '\0';
    r = beginPost();
    if (!r)
    {
        txRaw(text);
        r = endPost();
    }
    if (!r)
    {
        r = readBody(SINK_ID);
        network_close(url);
    }
    if (!r && jobIdLen == 0)
        r = ASK_GARBLED;
    if (!r)
        r = follow(sink);
    if (!gotText)
        endSpin();
    flushWord();
    newLineIfNeeded();
    return r;
}

/* ------------------------------------------------------------------ */
/* The disk, through the ROM's DSKCON                                  */
/* ------------------------------------------------------------------ */

#define DIR_TRACK  17
#define GRANS      68

static byte dskcon(byte op, byte trk, byte s, byte *buf)
{
    byte tries = 3;

    do
    {
        *(byte *) 0xEA = op;        /* 2 reads, 3 writes                */
        *(byte *) 0xEB = drive;
        *(byte *) 0xEC = trk;
        *(byte *) 0xED = s;
        *(byte **) 0xEE = buf;
        *(byte *) 0xF0 = 0;
        asm
        {
            pshs    u,y,x,dp,b,a
            clra
            tfr     a,dp
            jsr     [$C004]
            puls    a,b,dp,x,y,u
        }
    } while (*(byte *) 0xF0 && --tries);
    return *(byte *) 0xF0;
}

static byte granTrack(byte g)
{
    byte t = g >> 1;
    return t >= DIR_TRACK ? t + 1 : t;
}

static byte granSector(byte g)
{
    return (g & 1) ? 10 : 1;
}

static void diskError(void)
{
    byte st = *(byte *) 0xF0;

    newLineIfNeeded();
    label("DISK");
    if (st & 0x40)
        putStr("Write protected.\n");
    else if (st & 0x80)
        putStr("Drive not ready. Is a disk in it?\n");
    else
    {
        putStr("Disk error ");
        writeDecWord(st);
        putStr(".\n");
    }
}

/* "NAME", "NAME/BAS", "NAME:1": sets fname and drive. FALSE if it is no name. */
static BOOL parseName(const char *s)
{
    byte n = 0;
    byte end = 8;
    char c;

    drive = *(byte *) 0x095A;       /* the ROM's default drive          */
    if (drive > 3)
        drive = 0;
    memcpy(fname, "        BAS", 12);
    while (*s == ' ' || *s == '"')
        ++s;
    while ((c = *s++) != '\0' && c != '"')
    {
        if (c == '/' || c == '.')
        {
            if (n == 0 || end == 11)
                return FALSE;
            memcpy(fname + 8, "   ", 3);
            n = 8;
            end = 11;
        }
        else if (c == ':')
        {
            if (*s < '0' || *s > '3')
                return FALSE;
            drive = (byte) (*s - '0');
            break;
        }
        else
        {
            c = (char) toupper(c);
            if (c <= ' ' || n >= end)
                return FALSE;
            fname[n++] = c;
        }
    }
    return fname[0] > ' ' && !(fname[0] >= '0' && fname[0] <= '9');
}

static void showName(const char *n)
{
    byte i;
    for (i = 0; i < 8 && n[i] != ' '; ++i)
        writeChar((byte) n[i]);
    writeChar('/');
    for (i = 8; i < 11 && n[i] != ' '; ++i)
        writeChar((byte) n[i]);
}

/*
 * Read the FAT and look for fname. 0: error (told), 1: found, 2: not there.
 * entSec/entPos: its place, or the first free one (entSec 0: none).
 */
static byte findFile(void)
{
    byte s;
    word p;
    BOOL last = FALSE;

    entSec = 0;
    if (dskcon(2, DIR_TRACK, 2, fat))
    {
        diskError();
        return 0;
    }
    for (s = 3; s <= 11 && !last; ++s)
    {
        if (dskcon(2, DIR_TRACK, s, sec))
        {
            diskError();
            return 0;
        }
        for (p = 0; p < 256; p += 32)
        {
            if (sec[p] == 0 || sec[p] == 0xFF)
            {
                if (!entSec)
                {
                    entSec = s;
                    entPos = (byte) p;
                }
                if (sec[p] == 0xFF)
                {
                    last = TRUE;
                    break;
                }
                continue;
            }
            if (memcmp(sec + p, fname, 11) == 0)
            {
                entSec = s;
                entPos = (byte) p;
                memcpy(ent, sec + p, 32);
                return 1;
            }
        }
    }
    return 2;
}

static byte freeGrans(void)
{
    byte g;
    byte n = 0;
    for (g = 0; g < GRANS; ++g)
        if (fat[g] == 0xFF)
            ++n;
    return n;
}

static void doDir(const char *arg)
{
    byte s;
    word p;
    byte n = 0;

    parseName("X");
    while (*arg == ' ' || *arg == ':')
        ++arg;
    if (*arg >= '0' && *arg <= '3')
        drive = (byte) (*arg - '0');
    memcpy(fname, "           ", 11);      /* no file has this name     */
    if (!findFile())
        return;
    for (s = 3; s <= 11; ++s)
    {
        if (dskcon(2, DIR_TRACK, s, sec))
        {
            diskError();
            return;
        }
        for (p = 0; p < 256; p += 32)
        {
            if (sec[p] == 0xFF)
            {
                s = 11;
                break;
            }
            if (sec[p] == 0)
                continue;
            moveCursor((byte) (n % 3) * 14, getCursorRow());
            showName((char *) sec + p);
            if (++n % 3 == 0)
                writeChar('\n');
        }
    }
    newLineIfNeeded();
    putStr("Drive ");
    writeDecWord(drive);
    putStr(": ");
    writeDecWord(n);
    putStr(" files, ");
    writeDecWord(freeGrans());
    putStr(" granules free.\n");
}

/* Fetch a granule of the program: flag, checksum (2), bytes. */
static byte fetchPart(word offset)
{
    byte r;
    byte tries = 4;
    word sum;
    word i;

    do
    {
        bridgeUrl("/f/");
        urlAddNum(offset);
        r = getUrl(SINK_FILE);
        if (r)
            return r;
        if (fileLen >= 3)
        {
            sum = 0;
            for (i = 3; i < fileLen; ++i)
                sum += fileBuf[i];
            if (sum == (((word) fileBuf[1] << 8) | fileBuf[2]) && (fileBuf[0] == 'M' || fileBuf[0] == 'E'))
                return 0;
        }
    } while (--tries);
    return ASK_GARBLED;
}

/*
 * Nothing of the disk's own is touched until all of the program is written and
 * read back: its granules were free. Then the FAT, then the directory entry,
 * and only then are the granules of a file it replaces given up.
 */
static void doSave(const char *arg)
{
    byte r;
    byte k;
    byte g;
    byte first = 0xFF;
    byte prev = 0xFF;
    byte old = 0xFF;
    byte sectors;
    byte i;
    byte b;
    word offset = 0;
    word len;
    byte *p;
    BOOL more = TRUE;

    if (!parseName(arg))
    {
        putStr("/SAVE NAME, or NAME:1 for drive 1. Up to\n8 letters or digits, a letter first.\n");
        return;
    }
    k = findFile();
    if (!k)
        return;
    if (!entSec)
    {
        putStr("The directory is full.\n");
        return;
    }
    if (k == 1)
    {
        showName(fname);
        putStr(" is there already. Replace it? (Y/N) ");
        b = waitKeyBlinkingCursor();
        writeChar(b == 'y' || b == 'Y' ? 'Y' : 'N');
        writeChar('\n');
        if (b != 'y' && b != 'Y')
            return;
        old = ent[13];
    }
    putStr("Saving ");
    showName(fname);
    putStr(" to drive ");
    writeDecWord(drive);
    startSpin();

    while (more)
    {
        gotText = FALSE;
        r = fetchPart(offset);
        if (r)
        {
            endSpin();
            explainError(r);
            putStr("Not saved.\n");
            return;
        }
        more = (fileBuf[0] == 'M');
        len = fileLen - 3;
        if (len == 0)
        {
            endSpin();
            putStr("\nThere is no program to save yet.\n");
            return;
        }
        for (g = 0; g < GRANS && fat[g] != 0xFF; ++g)
            ;
        if (g == GRANS)
        {
            endSpin();
            putStr("\nThe disk is full. Not saved.\n");
            return;
        }
        sectors = (byte) ((len + 255) >> 8);
        for (i = 0; i < sectors; ++i)
        {
            p = fileBuf + 3 + ((word) i << 8);
            b = granSector(g) + i;
            if (dskcon(3, granTrack(g), b, p) || dskcon(2, granTrack(g), b, sec))
            {
                endSpin();
                diskError();
                putStr("Not saved.\n");
                return;
            }
            if (memcmp(sec, p, 256) != 0)
            {
                endSpin();
                putStr("\nThe disk did not keep it. Not saved.\n");
                return;
            }
        }
        fat[g] = 0xC0 + sectors;
        if (prev == 0xFF)
            first = g;
        else
            fat[prev] = g;
        prev = g;
        offset += len;
    }

    memset(ent, 0, 32);
    memcpy(ent, fname, 11);
    ent[11] = 0;                    /* a BASIC program                  */
    ent[12] = 0xFF;                 /* in ASCII                         */
    ent[13] = first;
    len -= (word) (sectors - 1) << 8;
    ent[14] = (byte) (len >> 8);
    ent[15] = (byte) len;
    r = dskcon(3, DIR_TRACK, 2, fat);
    if (!r)
        r = dskcon(2, DIR_TRACK, entSec, sec);
    if (!r)
    {
        memcpy(sec + entPos, ent, 32);
        r = dskcon(3, DIR_TRACK, entSec, sec);
    }
    if (!r && old < GRANS)
    {
        for (i = 0; i < GRANS && old < GRANS; ++i)
        {
            b = fat[old];
            fat[old] = 0xFF;
            old = b;
        }
        r = dskcon(3, DIR_TRACK, 2, fat);
    }
    endSpin();
    if (r)
    {
        diskError();
        return;
    }
    putStr("\nSaved, ");
    writeDecWord(offset);
    putStr(" bytes. In BASIC: RUN\"");
    for (i = 0; i < 8 && fname[i] != ' '; ++i)
        writeChar((byte) fname[i]);
    if (memcmp(fname + 8, "BAS", 3) != 0)
    {
        writeChar('/');
        for (i = 8; i < 11 && fname[i] != ' '; ++i)
            writeChar((byte) fname[i]);
    }
    if (drive != *(byte *) 0x095A)
    {
        writeChar(':');
        writeDecWord(drive);
    }
    putStr("\"\n");
}

static byte sendPart(word offset, word len)
{
    byte r;
    word i;

    bridgeUrl("/u/");
    urlAddNum(offset);
    r = beginPost();
    if (r)
        return r;
    for (i = 0; i < len; ++i)
    {
        txByte((byte) hexDigits[fileBuf[i] >> 4]);
        txByte((byte) hexDigits[fileBuf[i] & 15]);
    }
    r = endPost();
    if (r)
        return r;
    fileLen = 0;
    r = readBody(SINK_FILE);        /* "OK"; fileBuf is sent by now     */
    network_close(url);
    if (!r && (fileLen != 2 || fileBuf[0] != 'O'))
        r = ASK_GARBLED;
    return r;
}

static void doLoad(const char *arg)
{
    byte k;
    byte g;
    byte v;
    byte i;
    byte n;
    byte r = 0;
    word len;
    word offset = 0;

    if (!parseName(arg))
    {
        putStr("/LOAD NAME, or NAME:1 for drive 1.\n");
        return;
    }
    k = findFile();
    if (!k)
        return;
    if (k == 2)
    {
        showName(fname);
        putStr(" is not on that disk. /DIR lists it.\n");
        return;
    }
    if (ent[11] != 0)
    {
        putStr("That is not a BASIC program.\n");
        return;
    }
    putStr("Loading ");
    showName(fname);
    startSpin();
    g = ent[13];
    for (k = 0; k < GRANS && g < GRANS && !r; ++k)
    {
        v = fat[g];
        n = v >= 0xC0 ? v & 0x0F : 9;
        if (n > 9)
            n = 9;
        for (i = 0; i < n; ++i)
            if (dskcon(2, granTrack(g), granSector(g) + i, fileBuf + ((word) i << 8)))
            {
                endSpin();
                diskError();
                return;
            }
        len = (word) n << 8;
        if (v >= 0xC0 && n > 0)
            len = len - 256 + (((word) ent[14] << 8) | ent[15]);
        if (len > 0)
        {
            gotText = FALSE;
            r = sendPart(offset, len);
        }
        offset += len;
        g = v;
    }
    endSpin();
    writeChar('\n');
    if (r)
    {
        explainError(r);
        return;
    }
    label("AI");
    resetPrinter();
    startSpin();
    bridgeUrl("/u/end/");
    for (i = 0; i < 8 && fname[i] != ' '; ++i)
    {
        char one[2];
        one[0] = fname[i];
        one[1] = '\0';
        urlAdd(one);
    }
    jobIdLen = 0;
    jobId[0] = '\0';
    r = getUrl(SINK_ID);
    if (!r && jobIdLen)
        r = follow(SINK_TEXT);
    if (!gotText)
        endSpin();
    flushWord();
    newLineIfNeeded();
    if (r)
        explainError(r);
}

/* ------------------------------------------------------------------ */
/* Keyboard input                                                      */
/* ------------------------------------------------------------------ */

/*
 * The question being typed is laid out with the same whole-word wrapping as
 * the answers: a word that no longer fits jumps to the next line as you
 * type, and jumps back if backspacing makes it fit again. Character
 * positions are not stored; inputWalk() recomputes them from the text, so
 * the layout always matches what the rules say.
 */
static byte inStartX;               /* where the question begins        */
static int  inStartY;               /* (goes negative if scrolled off)  */
static word inLen;

#define WALK_FIND   0               /* just locate index 'from'          */
#define WALK_ERASE  1               /* blank indexes from..to-1          */
#define WALK_DRAW   2               /* draw indexes from..to-1           */

static byte walkX;                  /* WALK_FIND result                 */
static int  walkY;

/* Lay out input[0..n-1]; act on indexes from..to-1. */
static void inputWalk(word n, word from, word to, byte mode)
{
    byte x = inStartX;
    int y = inStartY;
    word j;
    word w;
    char c;

    if (mode == WALK_FIND)          /* must reach 'from' to wrap its word */
        to = n;
    for (j = 0; j < n && j < to; ++j)
    {
        c = input[j];
        if (c != ' ')
        {
            if (j == 0 || input[j - 1] == ' ')
            {
                /* a new word: move it down whole if it doesn't fit */
                for (w = j; w < n && input[w] != ' '; ++w)
                    ;
                w -= j;
                if (x > 0 && (word) x + w > COLS)
                {
                    x = 0;
                    ++y;
                }
            }
            if (x >= COLS)          /* word longer than a line: split  */
            {
                x = 0;
                ++y;
            }
        }
        if (j == from)
        {
            walkX = x;
            walkY = y;
            if (mode == WALK_FIND)
                return;
        }
        if (j >= from && x < COLS)
        {
            if (mode == WALK_DRAW)
            {
                while (y > ROWS - 1)    /* scroll the screen up         */
                {
                    moveCursor(0, ROWS - 1);
                    writeChar('\n');
                    --inStartY;
                    --y;
                }
                if (y >= 0)             /* skip what scrolled off top */
                {
                    moveCursor(x, (byte) y);
                    writeChar((byte) c);
                }
            }
            else if (y >= 0 && y < ROWS)
            {
                moveCursor(x, (byte) y);
                writeChar(' ');
            }
        }
        if (x < COLS)               /* a space at line end takes no room */
            ++x;
    }
    if (j == from)                  /* position just past the text      */
    {
        walkX = x;
        walkY = y;
    }
}

/* Index where the last word of input[0..n-1] starts (n if it ends in ' '). */
static word lastWordStart(word n)
{
    while (n > 0 && input[n - 1] != ' ')
        --n;
    return n;
}

/*
 * Typing must keep up with the keyboard at 0.89 MHz, so typeInputChar()
 * works from cached positions and touches only the current word: endX/endY
 * is where the next character goes, wordX/wordY where the last word
 * starts. Backspace, CLEAR and UP use the full layout, then resync.
 */
static byte endX;
static int  endY;
static byte wordX;
static int  wordY;

static void scrollIfBelow(void)
{
    while (endY > ROWS - 1)
    {
        moveCursor(0, ROWS - 1);
        writeChar('\n');
        --inStartY;
        --endY;
        --wordY;
    }
}

/* Put the blinking cursor at endX/endY (or, past a full line, at the
   start of the next line, which is where the next letter will go). */
static void placeInputCursor(void)
{
    scrollIfBelow();
    if (endX < COLS)
    {
        moveCursor(endX, (byte) endY);
        return;
    }
    if (endY == ROWS - 1)           /* make room for the cursor's line */
    {
        moveCursor(0, ROWS - 1);
        writeChar('\n');
        --inStartY;
        --endY;
        --wordY;
    }
    moveCursor(0, (byte) (endY + 1));
}

/* Recompute the cached positions from the text. */
static void resyncInput(void)
{
    inputWalk(inLen, lastWordStart(inLen), 0, WALK_FIND);
    wordX = walkX;
    wordY = walkY;
    inputWalk(inLen, inLen, 0, WALK_FIND);
    endX = walkX;
    endY = walkY;
    placeInputCursor();
}

static void typeInputChar(char c)
{
    word w;
    word k;

    input[inLen] = c;
    ++inLen;
    input[inLen] = '\0';

    if (c == ' ')
    {
        if (endX < COLS)            /* a space at line end takes no room */
        {
            moveCursor(endX, (byte) endY);
            writeChar(' ');
            ++endX;
        }
        placeInputCursor();
        return;
    }

    k = lastWordStart(inLen);
    w = inLen - k;                  /* length of the word, this char included */
    if (w == 1)                     /* first letter of a new word */
    {
        wordX = endX;
        wordY = endY;
        if (wordX >= COLS)
        {
            wordX = 0;
            ++wordY;
        }
        endX = wordX;
        endY = wordY;
    }
    else if (wordX > 0 && (word) wordX + w > COLS)
    {
        /* the word no longer fits: move what is typed so far down */
        moveCursor(wordX, (byte) wordY);
        for (w = 1; w < inLen - k; ++w)
            writeChar(' ');
        wordX = 0;
        ++wordY;
        endY = wordY;
        scrollIfBelow();
        moveCursor(0, (byte) wordY);
        for (w = k; w < inLen - 1; ++w)
            writeChar((byte) input[w]);
        endX = (byte) (inLen - 1 - k);
    }
    else if (endX >= COLS)          /* word longer than a line: split */
    {
        endX = 0;
        ++endY;
    }
    scrollIfBelow();
    moveCursor(endX, (byte) endY);
    writeChar((byte) c);
    ++endX;
    placeInputCursor();
}

/* Re-lay out the last word if removing a character moved it. */
static void backspaceInput(void)
{
    word k;
    byte ox;
    int oy;

    if (inLen == 0)
        return;
    inputWalk(inLen, inLen - 1, inLen, WALK_ERASE);
    --inLen;
    k = lastWordStart(inLen);
    if (k < inLen)
    {
        inputWalk(inLen + 1, k, 0, WALK_FIND);
        ox = walkX;
        oy = walkY;
        inputWalk(inLen, k, 0, WALK_FIND);
        if (ox != walkX || oy != walkY)
        {
            inputWalk(inLen + 1, k, inLen, WALK_ERASE);
            inputWalk(inLen, k, inLen, WALK_DRAW);
        }
    }
    input[inLen] = '\0';
    resyncInput();
}

static void clearInput(void)
{
    inputWalk(inLen, 0, inLen, WALK_ERASE);
    inLen = 0;
    input[0] = '\0';
    resyncInput();
}

/* Returns FALSE when BREAK is pressed. */
static BOOL readLine(void)
{
    byte k;

    newLineIfNeeded();
    label("YOU");
    inStartX = getCursorColumn();
    inStartY = getCursorRow();
    endX = wordX = inStartX;
    endY = wordY = inStartY;
    if (prefilled)                  /* a line to edit                   */
    {
        prefilled = FALSE;
        inLen = (word) strlen(input);
        inputWalk(inLen, 0, inLen, WALK_DRAW);
        resyncInput();
    }
    else
    {
        inLen = 0;
        input[0] = '\0';
    }

    for (;;)
    {
        k = waitKeyBlinkingCursor();

        if (k == K_BREAK)
            return FALSE;

        if (k == K_ENTER)
        {
            moveCursor(0, (byte) endY);
            writeChar('\n');
            return TRUE;
        }

        if (k == K_LEFT)
            backspaceInput();
        else if (k == K_CLEAR || k == K_SLEFT)
            clearInput();
        else if (k == K_UP)
        {
            if (inLen == 0 && lastQuestion[0])
            {
                strcpy(input, lastQuestion);
                inLen = (word) strlen(input);
                inputWalk(inLen, 0, inLen, WALK_DRAW);
                resyncInput();
            }
        }
        else if (k >= 32 && k < 127 && inLen < INPUT_MAX)
            typeInputChar((char) k);
    }
}

/* ------------------------------------------------------------------ */
/* Main                                                                */
/* ------------------------------------------------------------------ */

static const char *const vague[] = { "IT", "THIS", "THAT", "PROGRAM", NULL };

/* Is p the word w, in either case? */
static BOOL sameWord(const char *p, const char *w)
{
    for (; *w; ++p, ++w)
        if (toupper(*p) != *w)
            return FALSE;
    return *p == '\0' || *p == ' ';
}

/* If input begins with /cmd: what follows it, else NULL. */
static const char *command(const char *cmd)
{
    byte i;
    const char *p = input;

    if (*p == '/')
        ++p;
    for (i = 0; cmd[i]; ++i)
        if (toupper(p[i]) != cmd[i])
            return NULL;
    p += i;
    if (*p != '\0' && *p != ' ' && *p != '"' && *p != ':')
        return NULL;
    while (*p == ' ')
        ++p;
    /* Without the / it must be the word alone, or the word and one name:
       SAVE HELLO is a command, "save the score to disk" is for the model. */
    if (input[0] != '/')
    {
        const char *q = p;

        while (*q != '\0' && *q != ' ')
            ++q;
        while (*q == ' ')
            ++q;
        if (*q != '\0')
            return NULL;
        for (i = 0; vague[i]; ++i)          /* "save it": which name? */
            if (sameWord(p, vague[i]))
                return p + strlen(p);
    }
    return p;
}

int main(void)
{
    byte r;
    byte oldCase = *(byte *) 0x011A;   /* the ROM's CASFLG: BASIC wants capitals */
    const char *a;
    struct HiResTextScreenInit init =
    {
        COLS,
        writeCharAt_42cols,
        SCREEN_ADDR,
        TRUE,
        (word *) 0x112,
        0,
        NULL,
        NULL
    };

    initCoCoSupport();
    width(32);
    pmode(4, SCREEN_ADDR);
    pcls(255);
    screen(1, 0);
    initHiResTextScreen(&init);
    setCaseFlag(FALSE);

    strncpy(bridgeHost, BRIDGE_HOST, HOST_MAX);
    bridgeHost[HOST_MAX] = '\0';
    lastQuestion[0] = '\0';
    input[0] = '\0';
    prefilled = FALSE;

    showTitle();
    showHelp();
    if (network_init())
        putStr("\nWarning: FujiNet did not answer.\n");

    for (;;)
    {
        writeChar('\n');
        if (!readLine())
        {
            putStr("Back to BASIC? (Y/N) ");
            r = waitKeyBlinkingCursor();
            if (r == 'y' || r == 'Y')
                break;
            continue;
        }
        for (a = input; *a == ' '; ++a)
            ;
        if (*a == '\0')
            continue;
        strcpy(lastQuestion, input);

        if (command("QUIT") || command("EXIT"))
            break;
        if (a = command("HOST"))
        {
            if (*a)
            {
                strncpy(bridgeHost, a, HOST_MAX);
                bridgeHost[HOST_MAX] = '\0';
            }
            putStr("PC: ");
            putStr(bridgeHost);
            writeChar('\n');
            continue;
        }
        if (a = command("SAVE"))
        {
            doSave(a);
            continue;
        }
        if (a = command("LOAD"))
        {
            doLoad(a);
            continue;
        }
        if (a = command("DIR"))
        {
            doDir(a);
            continue;
        }
        if ((a = command("EDIT")) && (input[0] == '/' || isdigit(*a)))
        {
            strcpy((char *) sec, "/line ");
            strncpy((char *) sec + 6, a, 20);
            sec[26] = '\0';
            input[0] = '\0';
            r = ask((char *) sec, SINK_INPUT);
            if (r)
                explainError(r);
            else if (input[0])
                prefilled = TRUE;
            else
                putStr("There is no such line. /LIST shows them.\n");
            continue;
        }

        r = ask(input, SINK_TEXT);
        if (r)
            explainError(r);
    }

    closeHiResTextScreen();
    *(byte *) 0x011A = oldCase;
    pmode(0, 0);
    screen(0, 0);
    cls(255);
    return 0;
}
