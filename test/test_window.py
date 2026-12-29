"""test_window.py -- presses the window's own buttons, without showing it.  Uses the Ollama that runs here, if its model is there."""
import os, shutil, socket, subprocess, sys, tempfile, time
T = tempfile.mkdtemp(); ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT + "/app")
def port(): s = socket.create_server(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
os.environ.update(COCOCODE_HOME=T, COCOCODE_TNFS_PORT=str(port()))
import gi; gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
import setup, window
e = setup.Engine(); e.save(port=port(), folder=T + "/disks")
if not e.has_model(): print("test_window: skipped, no model here"); sys.exit()
bad = []
class App(Gtk.Application):
    def do_activate(self):
        self.hold(); w = self.w = window.Window(self, e); w.tell = lambda t, x: bad.append(x) or False; w.ask = lambda *a: True; self.steps = self.go(w); GLib.timeout_add(100, self.step); self.end = time.time() + 45
    def step(self):
        if time.time() > self.end: bad.append(f"stuck at {self.at}: {self.w.head.get_text()}, {self.w.sub.get_text()}"); self.quit(); return False
        try: next(self.steps); return True
        except StopIteration: self.quit(); return False
        except Exception as x: bad.append(f"{self.at}: {type(x).__name__} {x}"); self.quit(); return False
    def go(self, w):
        def until(what, f):
            self.at = what
            while not f(): yield
        yield from until("not running", lambda: w.head.get_text() == "Not running" and w.main.get_label() == "Start" and w.main.get_sensitive())
        w.main.clicked(); assert w.main.get_label() == "Cancel" and w.prog.get_visible()
        yield from until("ready", lambda: w.head.get_text() == "Ready")
        assert w.main.get_label() == "Stop" and w.main.get_sensitive() and w.how.get_visible() and not w.prog.get_visible() and os.path.exists(T + "/disks/COCOCODE.DSK")
        import urllib.request; urllib.request.urlopen(f"http://127.0.0.1:{e.conf['port']}/ask", b"/new").read(); w.follow(); yield; time.sleep(.3); w.follow(); b = w.text.get_buffer(); assert "'/new'" in b.get_text(b.get_start_iter(), b.get_end_iter(), False), "the CoCo's requests are not shown"
        w.settings_form(); w.main.clicked(); yield from until("stopped", lambda: w.head.get_text() == "Not running"); assert not e.server_up() and not e.tnfs_up()
        w.main.clicked(); yield from until("ready again", lambda: w.head.get_text() == "Ready"); w.leave(); assert not e.server_up(), "still running after the window closed"
App(application_id="test.window" + str(os.getpid())).run([])
e.stop(); shutil.rmtree(T); print("test_window:", "; ".join(bad) or "ok"); sys.exit(bool(bad))
