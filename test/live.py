"""live.py [MODEL] -- one real session: the emulated CoCo, the simulated FujiNet, the real server and the real model."""
import os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_coco as T, fujisim, basic
t = tempfile.mkdtemp(); p = T.port(); r = T.Rig.__new__(T.Rig); r.t = t
r.srv = subprocess.Popen([sys.executable, T.ROOT + "/server/cococode.py", "--host", "127.0.0.1", "--port", str(p)] + (["--model", sys.argv[1]] if len(sys.argv) > 1 else []), stdout=open(t + "/log", "w"), env=dict(os.environ, COCOCODE_STATE=t + "/state"))
time.sleep(1.5); r.fn = fujisim.FujiNet([T.ROOT + "/cococode.dsk"]); r.c = fujisim.Coco(r.fn)
try:
    r.c.wait("YOU"); r.say(f"/host 127.0.0.1:{p}", f"PC: 127.0.0.1:{p}")
    for q in ("write a times table quiz with 5 questions", "ask 10 questions and beep when it is right"):
        t0 = time.time(); r.c.type(q + "\\r"); r.c.run(2); time.sleep(1); end = time.time() + 280
        while r.c.screen().split("\n")[-1] != "YOU" and time.time() < end: r.c.run(.3); time.sleep(.1)
        assert "Tested OK" in r.c.screen().split("YOU ")[-1], "no Tested OK"; print(f"--- {q}: {time.time() - t0:.0f} s\n{r.c.screen()}", flush=True)
    r.say("/save quiz", 'RUN"QUIZ"'); f = r.file(0, "QUIZ.BAS").decode("latin-1").replace("\r", "\n"); print("--- QUIZ.BAS on the CoCo's disk\n" + f)
    r.c.type("/quit\\r"); r.c.wait("OK", hires=False); r.c.type('RUN"QUIZ"\\r'); r.c.run(6); r.c.type("5\\r"); r.c.run(2); print("--- RUN\"QUIZ\" on the CoCo\n" + r.c.text())
except Exception as e: print("FAIL", e, r.c.screen())
finally: print(open(t + "/log").read()[-500:]); r.close()
