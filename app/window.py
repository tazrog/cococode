"""window.py -- the CocoCode window: sets everything up, starts and stops it, shows what is going on."""
import json, os, sys, threading, time
import gi
gi.require_version("Gtk", "3.0"); gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import setup
CSS = b"""
.title { font-size: 17pt; font-weight: bold; }
.dim { opacity: .68; }
.card { background: alpha(currentColor, .05); border-radius: 10px; padding: 14px 16px; }
.dot { font-size: 15pt; }
.dot.ok { color: #2f9e44; } .dot.todo, .dot.warn { color: #e08600; } .dot.off { color: #8a8f98; } .dot.busy { color: #1c7ed6; }
.coco { font-family: monospace; font-size: 11pt; background: #0a7d32; color: #04210e; border-radius: 8px; }
.coco label { color: #04210e; }
.log text, .log { font-family: monospace; font-size: 9pt; }
"""
PARTS = [("ollama", "Ollama", "runs the model"), ("model", "The model", "writes the BASIC"), ("roms", "CoCo ROMs", "to test programs"), ("tnfs", "TNFS server", "gives FujiNet the disk"), ("disk", "CoCo disk", "the program for your CoCo"), ("server", "CocoCode", "answers the CoCo")]
WORDS = {"ok": "OK", "todo": "To do", "off": "Not running", "warn": "Look here", "busy": "Checking"}

class Window(Gtk.ApplicationWindow):
    def __init__(self, app, engine=None):
        super().__init__(application=app, title="CocoCode", default_width=720, default_height=700)
        self.engine = engine or setup.Engine(); self.engine.log = lambda m: GLib.idle_add(self.say, m); self.engine.progress = lambda w, p: GLib.idle_add(self.show_progress, w, p)
        self.busy = False; self.looking = False; self.state = {}; self.seen = os.path.getsize(setup.DATA + "/log/cococode.txt") if os.path.exists(setup.DATA + "/log/cococode.txt") else 0; self.closing = False
        c = Gtk.CssProvider(); c.load_from_data(CSS); Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), c, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        bar = Gtk.HeaderBar(show_close_button=True, title="CocoCode", subtitle="Color BASIC written to order"); self.set_titlebar(bar)
        b = Gtk.Button.new_from_icon_name("emblem-system-symbolic", Gtk.IconSize.BUTTON); b.set_tooltip_text("Settings"); b.get_accessible().set_name("Settings"); b.connect("clicked", self.settings); bar.pack_end(b); self.gear = b
        self.body = self.build(); sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER); sw.add(self.body); self.add(sw); self.connect("delete-event", self.leave)
        self.look(); GLib.timeout_add_seconds(4, self.tick)
    @staticmethod
    def label(t="", cls=None, wrap=True, **k):
        l = Gtk.Label(label=t, xalign=0, wrap=wrap, wrap_mode=Pango.WrapMode.WORD_CHAR, **k)
        if cls: l.get_style_context().add_class(cls)
        return l
    def build(self):
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin=20)
        top = Gtk.Box(spacing=12); t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3); self.head = self.label("Looking at this PC", "title"); self.sub = self.label("", "dim"); t.pack_start(self.head, 0, 0, 0); t.pack_start(self.sub, 0, 0, 0); top.pack_start(t, 1, 1, 0)
        self.main = Gtk.Button(label="Set up", valign=Gtk.Align.CENTER, sensitive=False); self.main.set_size_request(130, 42); self.main.get_style_context().add_class("suggested-action"); self.main.connect("clicked", self.pressed); top.pack_end(self.main, 0, 0, 0); v.pack_start(top, 0, 0, 0)
        self.prog = Gtk.ProgressBar(show_text=True, no_show_all=True); v.pack_start(self.prog, 0, 0, 0)
        g = Gtk.Grid(column_spacing=12, row_spacing=12); g.get_style_context().add_class("card"); self.rows = {}
        for i, (k, name, what) in enumerate(PARTS):
            dot = Gtk.Label(label="●", valign=Gtk.Align.START); dot.get_style_context().add_class("dot"); n = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); n.pack_start(self.label(f"<b>{name}</b>", use_markup=True, wrap=False), 0, 0, 0); n.pack_start(self.label(what, "dim", wrap=False), 0, 0, 0)
            st = self.label("", wrap=False, width_chars=11, valign=Gtk.Align.START); d = self.label("", hexpand=True, selectable=True, valign=Gtk.Align.START, max_width_chars=34); b = Gtk.Button(no_show_all=True, valign=Gtk.Align.START); b.connect("clicked", self.row_button, k)
            for j, w in enumerate((dot, n, st, d, b)): g.attach(w, j, i, 1, 1)
            self.rows[k] = (dot, st, d, b)
        v.pack_start(g, 0, 0, 0)
        self.how = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, no_show_all=True); h = self.label("On the CoCo", "title"); h.show(); self.how.pack_start(h, 0, 0, 0); self.steps = self.label("", selectable=True); self.steps.show(); self.how.pack_start(self.steps, 0, 0, 0)
        e = Gtk.EventBox(); e.get_style_context().add_class("coco"); e.add(self.label('RUN"COCOCODE"\n\nWRITE A GAME WHERE I CATCH FALLING STARS\nMAKE THE STARS FASTER\nSAVE STARS', wrap=False, margin=14)); e.show_all(); self.how.pack_start(e, 0, 0, 0); v.pack_start(self.how, 0, 0, 0)
        x = Gtk.Expander(label="What is going on"); s = Gtk.ScrolledWindow(min_content_height=170, margin_top=8); s.get_style_context().add_class("log"); self.text = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=8, right_margin=8, top_margin=6); s.add(self.text); x.add(s); v.pack_start(x, 0, 0, 0); self.expander = x
        return v
    # ---- what is shown ---------------------------------------------------------------------------
    def say(self, m):
        b = self.text.get_buffer(); b.insert(b.get_end_iter(), f"{time.strftime('%H:%M:%S')}  {m}\n")
        if b.get_line_count() > 600: b.delete(b.get_start_iter(), b.get_iter_at_line(200))
        self.text.scroll_mark_onscreen(b.create_mark(None, b.get_end_iter(), False)); return False
    def show_progress(self, w, p):
        if self.busy:
            self.prog.set_text(w)
            if p is None: self.prog.pulse()
            else: self.prog.set_fraction(min(1, p))
        return False
    def paint(self, s):
        self.looking = False; self.state = s
        for k, p in s.items():
            dot, st, d, b = self.rows[k]; c = dot.get_style_context()
            for x in ("ok", "todo", "off", "warn", "busy"): c.remove_class(x)
            c.add_class(p.state); st.set_text(WORDS[p.state]); d.set_text(p.text)
        self.button("roms", None if s["roms"].state == "ok" else "Choose…"); self.button("disk", "Show" if s["disk"].state == "ok" else None)
        up = s["server"].state == "ok"; ready = up and all(s[k].state == "ok" for k in ("ollama", "model", "tnfs", "disk")); mine = getattr(s["server"], "mine", False)
        if not self.busy:
            todo = [k for k in ("ollama", "model", "disk") if s[k].state == "todo"]
            if ready: self.head.set_text("Ready"); self.sub.set_text(f"Waiting for your CoCo, at {self.engine.host() or 'no network'}"); self.main.set_label("Stop"); self.main.set_sensitive(mine)
            elif s["ollama"].state == "todo" or s["model"].state == "todo": self.head.set_text("Not set up yet"); self.sub.set_text("One button fetches what is missing, makes the disk and starts everything"); self.main.set_label("Set up"); self.main.set_sensitive(True)
            else: self.head.set_text("Not running"); self.sub.set_text("Start makes the disk ready and starts what your CoCo needs"); self.main.set_label("Start"); self.main.set_sensitive(True)
            c = self.main.get_style_context(); (c.remove_class if ready else c.add_class)("suggested-action")
        self.how.set_visible(ready and not self.busy)
        if ready:
            t = f"1.  In FujiNet's setup, choose the host  {self.engine.ip()}  (type it in if it is not there).\n2.  Put  {setup.DISK}  in drive 0. Choose read and write, or SAVE cannot work.\n3.  Reset the CoCo and type this. BREAK stops an answer, HELP shows the rest."
            if self.engine.firewall(): t += f"\n\nThis PC has a firewall. If the CoCo cannot reach it, open these:\nsudo ufw allow {self.engine.conf['port']}/tcp\nsudo ufw allow {setup.TNFS_PORT}"
            self.steps.set_text(t)
        return False
    def button(self, k, t): b = self.rows[k][3]; b.set_visible(bool(t)); b.set_label(t or "")
    def look(self):
        if self.looking: return
        self.looking = True
        def go():
            try: s = self.engine.status()
            except Exception as e: self.looking = False; GLib.idle_add(self.say, f"{type(e).__name__}: {e}"); return
            GLib.idle_add(self.paint, s)
        threading.Thread(target=go, daemon=True).start()
    def tick(self):
        if self.closing: return False
        if not self.busy: self.look()
        self.follow(); return True
    def follow(self):
        """what the CoCo asked for, from the server's own log"""
        try:
            with open(setup.DATA + "/log/cococode.txt", errors="replace") as f:
                n = os.fstat(f.fileno()).st_size
                if self.seen > n: self.seen = 0
                f.seek(self.seen); t = f.read(); self.seen = n
        except OSError: return
        for l in t.splitlines():
            if " job " in l or "done in" in l or "loaded" in l or "error" in l: self.say(l[9:] if l[2:3] == ":" else l)
    # ---- what is done ------------------------------------------------------------------------------
    def ask(self, title, text, yes, no="Cancel"):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION, text=title, secondary_text=text); d.add_button(no, Gtk.ResponseType.CANCEL); d.add_button(yes, Gtk.ResponseType.OK); d.set_default_response(Gtk.ResponseType.OK); r = d.run(); d.destroy(); return r == Gtk.ResponseType.OK
    def tell(self, title, text): d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.CLOSE, text=title, secondary_text=text); d.run(); d.destroy(); return False
    def pressed(self, *a):
        if self.busy: self.engine.cancel.set(); self.main.set_sensitive(False); self.prog.set_text("Stopping"); return
        if self.main.get_label() == "Stop": return self.work("Stopping", self.engine.stop)
        need = self.engine.to_fetch()
        if need and not self.ask("Fetch what is missing?", "\n".join(f"•  {w}: {setup.gb(n)}, from {f}" for w, n, f in need) + "\n\nThis can take a while. You can stop and go on later. Nothing you write goes to the internet.", "Fetch and set up"): return
        self.work("Setting up", self.engine.setup)
    def work(self, title, f, after=None):
        self.busy = True; self.head.set_text(title); self.sub.set_text(""); self.main.set_label("Cancel"); self.main.set_sensitive(title != "Stopping"); self.gear.set_sensitive(False); self.prog.set_fraction(0); self.prog.set_text(title); self.prog.show(); self.how.hide()
        def go():
            e = None
            try: f()
            except setup.Cancelled: pass
            except setup.Failed as x: e = str(x)
            except Exception as x: e = f"{type(x).__name__}: {x}"
            GLib.idle_add(done, e)
        def done(e):
            self.busy = False; self.prog.hide(); self.gear.set_sensitive(True); self.main.set_sensitive(True); self.look()
            if e: self.say(e); self.tell("That did not work", e)
            if after: after()
            return False
        threading.Thread(target=go, daemon=True).start()
    def row_button(self, b, k):
        if k == "disk":
            try: Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(self.engine.folder()[0]).get_uri(), None)
            except GLib.Error as e: self.tell("The folder could not be opened", e.message)
        if k == "roms": self.choose_roms()
    def choose_roms(self):
        d = Gtk.FileChooserDialog(title="The folder with the CoCo ROMs", transient_for=self, action=Gtk.FileChooserAction.SELECT_FOLDER); d.add_button("Cancel", Gtk.ResponseType.CANCEL); d.add_button("Choose", Gtk.ResponseType.OK); f = d.get_filename() if d.run() == Gtk.ResponseType.OK else None; d.destroy()
        if not f: return
        def go():
            gone = self.engine.find_roms(f)
            if gone: raise setup.Failed(f"Not in that folder: {', '.join(gone)}. It takes Color BASIC 1.3, Extended Color BASIC 1.1 and Disk BASIC 1.1; the files may have any names.")
            self.engine.save(roms=f)
            if self.engine.pid("cococode"): self.engine.kill("cococode"); self.engine.start_server()
        self.work("Looking for the ROMs", go)
    def settings(self, *a):
        d = Gtk.Dialog(title="Settings", transient_for=self, modal=True); d.add_button("Cancel", Gtk.ResponseType.CANCEL); d.add_button("Save", Gtk.ResponseType.OK); d.set_default_response(Gtk.ResponseType.OK); w = self.settings_form(); d.get_content_area().add(w[0]); d.show_all()
        if d.run() == Gtk.ResponseType.OK: new = dict(model=w[1].get_active_id() or self.engine.conf["model"], folder=w[2].get_filename() or self.engine.conf["folder"], keep=w[3].get_active())
        else: new = None
        d.destroy()
        if not new: return
        old = dict(self.engine.conf); self.engine.save(**new); run = self.engine.pid("cococode")
        if run and (old["model"] != new["model"] or old["folder"] != new["folder"] and self.engine.pid("tnfs")):
            if old["folder"] != new["folder"]: self.engine.kill("tnfs")
            self.pressed_setup()
        else: self.look()
    def pressed_setup(self): self.main.set_label("Start"); self.pressed()
    def settings_form(self):
        g = Gtk.Grid(column_spacing=14, row_spacing=12, margin=18); m = Gtk.ComboBoxText(); known = {n: f"{n}: {t}" for n, _, t in setup.MODELS}
        for n in self.engine.installed_models() + [self.engine.conf["model"]]: known.setdefault(n, f"{n}: on this PC")
        for n, t in known.items(): m.append(n, t)
        m.set_active_id(self.engine.conf["model"])
        for r in m.get_cells(): r.set_property("ellipsize", Pango.EllipsizeMode.END); r.set_property("max-width-chars", 48)
        f = Gtk.FileChooserButton(title="The folder for the CoCo disks", action=Gtk.FileChooserAction.SELECT_FOLDER); p = self.engine.conf["folder"]; os.makedirs(p, exist_ok=True); f.set_filename(p); others = self.engine.folder()[1]; f.set_sensitive(not others)
        k = Gtk.CheckButton(label="Keep running when this window is closed", active=bool(self.engine.conf["keep"]))
        for i, (t, w) in enumerate((("Model", m), ("Disks", f))): l = self.label(t, wrap=False); l.set_mnemonic_widget(w); g.attach(l, 0, i, 1, 1); w.set_hexpand(True); g.attach(w, 1, i, 1, 1)
        if others: g.attach(self.label(f"This PC's own TNFS server is used, so the disk is in the folder it shares: {self.engine.folder()[0]}", "dim", max_width_chars=48), 1, 2, 1, 1)
        g.attach(k, 1, 3, 1, 1); g.attach(self.label(f"CocoCode {setup.VERSION}. Settings, programs and logs are in {setup.DATA}", "dim", max_width_chars=48), 1, 4, 1, 1); return g, m, f, k
    def leave(self, *a):
        if self.busy:
            if not self.ask("Stop setting up?", "What was fetched is kept; next time it goes on from there.", "Stop", "Go on"): return True
            self.engine.cancel.set()
        elif self.engine.pid("cococode") and not self.engine.conf["keep"]:
            if not self.ask("Close CocoCode?", "The CoCo cannot reach it when it is closed. (Settings can keep it running.)", "Close"): return True
        self.closing = True
        if not self.engine.conf["keep"]: self.hide(); self.engine.stop()
        return False

class App(Gtk.Application):
    def __init__(self): super().__init__(application_id="io.github.cococode.CocoCode"); GLib.set_prgname("cococode")
    def do_activate(self):
        w = self.get_active_window() or Window(self); w.show_all(); w.present()
if __name__ == "__main__": sys.exit(App().run(sys.argv[:1]))
