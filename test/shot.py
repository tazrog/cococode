"""shot.py OUT.png [ok|new|busy|settings] -- the window drawn to a picture, without showing it."""
import os, sys, tempfile
os.environ["COCOCODE_HOME"] = tempfile.mkdtemp(); ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT + "/app")
import gi; gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib
import setup, window
setup.Engine.ip = staticmethod(lambda: "192.168.1.20"); P = setup.Part; what = sys.argv[2] if len(sys.argv) > 2 else "ok"
OKAY = dict(ollama=P("ok", "Version 0.40.26 is running"), model=P("ok", "qwen2.5-coder:7b is installed"), roms=P("ok", "Every program is run on them before you get it"), tnfs=P("ok", "It shares /home/you/CocoCode Disks"), disk=P("ok", "/home/you/CocoCode Disks/COCOCODE.DSK"), server=P("ok", "Running for the CoCo at 192.168.1.20:8643", mine=True))
NEW = dict(ollama=P("todo", "Not on this PC: 1.8 GB to fetch from github.com"), model=P("off", "qwen2.5-coder:7b: known when Ollama runs"), roms=P("warn", "Not found: programs will come without having been tested. Choose the folder that has them"), tnfs=P("off", "Will share /home/you/CocoCode Disks"), disk=P("todo", "COCOCODE.DSK is not made yet"), server=P("off", "Not running", mine=False))
class App(Gtk.Application):
    def do_activate(self):
        window.Window.look = lambda s: None; window.Window.tick = lambda s: False; w = window.Window(self); body = w.body
        if what == "settings": body = w.settings_form()[0]
        else: body.get_parent().remove(body)
        o = Gtk.OffscreenWindow(); o.set_default_size(720, 100); o.add(body); o.show_all()
        if what != "settings": w.paint(NEW if what != "ok" else OKAY)
        if what == "busy": w.work("Setting up", lambda: __import__("time").sleep(9)); w.show_progress("Fetching Ollama: 0.7 GB of 1.8 GB", .4)
        def snap(): o.get_pixbuf().savev(sys.argv[1], "png", [], []); os._exit(0)
        GLib.timeout_add(700, snap); self.hold()
App(application_id="test.shot" + str(os.getpid())).run([])
