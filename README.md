# CocoCode

An AI that writes Color BASIC, for a CoCo with a FujiNet. The model runs on the PC; you type on the CoCo,
in plain words, and the program is saved to the CoCo's disk.

    CoCo (COCOCODE.BIN) -- FujiNet -- WiFi -- PC: server/cococode.py -- Ollama

What you type stays on your own network; the internet is only needed once, to fetch the model.

![The CocoCode window](docs/window.png)

## Install (Linux PC)

Download [dist/CocoCode-1.1.run](dist/CocoCode-1.1.run) (GitHub's "Download raw file" button), then:

    sh CocoCode-1.1.run

It wants about 8 GB of memory and 10 GB of disk, and a CoCo with FujiNet on the same network.

It needs no administrator. A window opens; press **Set up** (or **Start**). That does what is still missing, in this order:

1. Ollama, which runs the model (1.8 GB from github.com, checked against its checksum)
2. the model, qwen2.5-coder:7b (4.7 GB from ollama.com)
3. the CoCo ROMs, looked for on this PC. They are not included. Without them programs are not tested before you get them
4. a TNFS server, for FujiNet to get the disk from. One that runs on this PC already is used instead
5. `COCOCODE.DSK`, with this PC's address in it. A disk that exists keeps your programs, and a copy goes to `backup`
6. CocoCode itself

It asks before it fetches anything. The window then says what to choose on FujiNet. On the CoCo: `RUN"COCOCODE"`.

If the PC's address changes, press Stop and Start to put the new one on the disk, or type `/HOST 192.168.1.50:8643` on the CoCo.

Without the window: `cococode --setup`, `--status`, `--stop`. To remove it: `cococode --uninstall`.
Settings, programs, logs and backups are in `~/.local/share/cococode-data`. Text of a manual that you have, as `.txt` in
`manuals` there, is used for answering questions.

The TNFS server has no passwords (TNFS has none): anyone on the home network can read and change the disks in that one folder.
It does not answer addresses outside the home network.

From the source: `make` builds, `make installer` makes the one file, `server/start.sh` starts it by hand.

## On the CoCo

| Type | What happens |
|---|---|
| `write a dice game for two players` | a new program |
| `make it best of five`, `add a title` | changes the program |
| `what does line 40 do?` | an answer |
| `50 PRINT "HI"` / `50` | puts line 50 in / deletes it |
| `/EDIT 50` | brings line 50 up to change by hand |
| `/LIST`, `/LIST 50-90` | shows the program |
| `/TEST` | runs it on the PC's emulated CoCo and shows its text screen |
| `/FIX the ball gets stuck` | says what went wrong |
| `/UNDO`, `/NEW` | takes back the last change, starts over |
| `/SAVE NAME`, `/LOAD NAME`, `/DIR` | the CoCo's disk; `NAME:1` for drive 1 |
| `/QUIT` | back to BASIC; then `RUN"NAME"` |

The slash may be left out: `list`, `undo`, `save stars`. BREAK stops the model while it writes. `/LOAD` also reads programs saved by BASIC itself.

## How it works

Every program the model writes is tidied (long variable names, missing line numbers), checked, and RUN on real CoCo ROMs in an
emulator on the PC. If BASIC reports an error, the model gets the error and tries again, up to three times. That finds programs
that stop with an error; it cannot tell whether a program does what you meant.

The model gets reference cards (`server/knowledge.txt`), tested programs (`server/examples.txt`) and pages of the Extended Color
BASIC manual that fit the question. To teach it more, add cards or add programs to `train/more_programs.txt` and run `make`.

On 20 requests it had not seen (`test/bench.py`), qwen2.5-coder:7b got 9 of 12 new programs and 7 of 8 changes right, in about a
minute each; the trained 1.5B model, `cococode`, got 4 of 12 and 5 of 8 in about ten seconds. So the 7B is the default.

`model.txt` names the Ollama model; `server/start.sh --model NAME` tries another.

## Training

    python3 train/lessons.py                      # programs, changes and repairs, made from the examples
    .venv/bin/python train/train.py 150           # minutes; needs 8 GB free, so unload Ollama's models first
    .venv/bin/python train/export.py              # gives the result to Ollama as "cococode"
    python3 test/bench.py cococode new            # marks a model on requests it has not seen
    python3 test/bench.py cococode change

## Tests

`make test` needs no model: a whole installation in an empty home, the window's buttons, the TNFS server and the disks, the parts, the reference cards on the ROMs, and the CoCo program on an emulated CoCo with a
simulated FujiNet.

## License

MIT for CocoCode's own source. The compiled CoCo program contains fujinet-lib and is under the GPL version 3. See
[NOTICES.md](NOTICES.md). The CoCo's ROMs and Tandy's manuals are not here.
