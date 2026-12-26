# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The windows on Linux: "Getting DadsFam Meerkat ready" with its progress bar, and the question before a DadsFam update
is installed. GTK 4 when it is there (most desktops have it), zenity or kdialog when not, words on the terminal as the
last way out. The work itself runs in another thread; the window only shows how far it is."""
import os
import shutil
import subprocess
import threading

from . import util

TITLE = "DadsFam Meerkat"
HEADING = "Getting DadsFam Meerkat ready"
FIRST = "DadsFam Meerkat gets its secure browser engine from ungoogled-chromium and checks it. This happens once."


def has_display():
    return bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))


def _gtk():
    """GTK 4 through PyGObject, or None. Anything that goes wrong means "no GTK": another package can leave an empty gi
    folder behind (at-spi2-core's gi/overrides), which imports without being PyGObject."""
    try:
        import gi
        if not hasattr(gi, "require_version"):
            return None
        gi.require_version("Gtk", "4.0")
        from gi.repository import GLib, Gtk
        if not Gtk.init_check():
            return None
        return Gtk, GLib
    except Exception:  # noqa: BLE001
        return None


def _fraction(info):
    got, total = info.get("got"), info.get("total")
    if got is not None and total:
        return max(0.0, min(1.0, got / total))
    return None


# Where the work stands, in words, and how far along the whole job is (the download is most of it)
SHARE = {"waiting": (0, 0.01), "looking": (0.01, 0.03), "downloading": (0.03, 0.80), "unpacking": (0.80, 0.90),
         "layering": (0.90, 0.95), "testing": (0.95, 0.99),
         # bringing things over from DadsFam Browser (bringover.py)
         "reading": (0.02, 0.05), "closing": (0.05, 0.15), "engine": (0.15, 0.35), "bookmarks": (0.35, 0.65),
         "passwords": (0.65, 0.85), "history": (0.85, 0.95), "opening": (0.98, 1.0)}


def overall(info):
    lo, hi = SHARE.get(info.get("step"), (0, 0))
    f = _fraction(info)
    return lo + (hi - lo) * (f if f is not None else 0)


def detail(info):
    if info.get("step") == "downloading" and info.get("total"):
        return f"{util.size_words(info.get('got') or 0)} of {util.size_words(info['total'])}"
    return ""


def run_with_window(job, updater, logo=None):
    """Runs job() (which raises update.Problem) with a window. Returns True when it worked."""
    if has_display():
        gtk = _gtk()
        if gtk:
            return _gtk_window(gtk, job, updater, logo)
        if shutil.which("zenity"):
            return _zenity_window(job, updater)
        if shutil.which("kdialog"):
            return _kdialog_window(job, updater)
    return _terminal(job, updater)


def _gtk_window(gtk, job, updater, logo):
    Gtk, GLib = gtk
    result = {"ok": False}
    state = {"busy": False, "closing": False}
    app = Gtk.Application(application_id=None)

    def activate(app):
        win = Gtk.ApplicationWindow(application=app, title=TITLE)
        win.set_default_size(480, -1)
        win.set_resizable(False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{side}")(28)
        if logo and os.path.exists(logo):
            img = Gtk.Image.new_from_file(logo)
            img.set_pixel_size(64)
            img.set_halign(Gtk.Align.START)
            box.append(img)
        heading = Gtk.Label(xalign=0)
        heading.set_markup(f"<span size='x-large' weight='bold'>{GLib.markup_escape_text(HEADING)}</span>")
        heading.set_wrap(True)
        box.append(heading)
        text = Gtk.Label(label=FIRST, xalign=0, wrap=True)
        text.set_max_width_chars(52)
        box.append(text)
        bar = Gtk.ProgressBar()
        bar.set_margin_top(6)
        box.append(bar)
        small = Gtk.Label(label="", xalign=0)
        small.add_css_class("dim-label")
        box.append(small)
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.END)
        close = Gtk.Button(label="Close")
        again = Gtk.Button(label="Try again")
        again.add_css_class("suggested-action")
        buttons.append(close)
        buttons.append(again)
        buttons.set_visible(False)
        box.append(buttons)
        win.set_child(box)

        def show(info):
            bar.set_fraction(overall(info))
            text.set_label(info.get("text") or FIRST)
            small.set_label(detail(info))
            return False

        def finished(ok, message):
            state["busy"] = False
            if ok or state["closing"]:
                result["ok"] = ok
                win.close()
                app.quit()
                return False
            heading.set_markup(f"<span size='x-large' weight='bold'>{GLib.markup_escape_text('DadsFam Meerkat is not ready yet')}</span>")
            text.set_label(message)
            small.set_label("")
            bar.set_visible(False)
            buttons.set_visible(True)
            again.grab_focus()
            return False

        def work():
            updater.report = lambda info: GLib.idle_add(show, dict(info))
            try:
                job()
                GLib.idle_add(finished, True, "")
            except Exception as e:  # noqa: BLE001
                from .update import words_for
                util.log(f"window: {type(e).__name__}: {e}")
                GLib.idle_add(finished, False, words_for(e))

        def start(*_):
            heading.set_markup(f"<span size='x-large' weight='bold'>{GLib.markup_escape_text(HEADING)}</span>")
            bar.set_visible(True)
            bar.set_fraction(0)
            buttons.set_visible(False)
            state["busy"] = True
            threading.Thread(target=work).start()

        def closing(*_):
            # a download stops at once; a step that is half-way (unpacking, the start test) finishes first, out of
            # sight, so that nothing is left half-made and no test engine is left running
            updater.should_stop = lambda: True
            state["closing"] = True
            if not state["busy"]:
                app.quit()
                return False
            win.set_visible(False)
            return True

        again.connect("clicked", start)
        close.connect("clicked", lambda *_: closing())
        win.connect("close-request", closing)
        win.present()
        start()

    app.connect("activate", activate)
    app.run([])
    return result["ok"]


def _zenity_window(job, updater):
    while True:
        p = subprocess.Popen(["zenity", "--progress", f"--title={TITLE}", f"--text={HEADING}", "--percentage=0",
                              "--auto-close", "--width=460"], stdin=subprocess.PIPE, text=True,
                             stderr=subprocess.DEVNULL)

        def say(info, p=p):
            try:
                more = detail(info)
                p.stdin.write(f"{int(overall(info) * 100)}\n# {info.get('text') or HEADING}{' - ' + more if more else ''}\n")
                p.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                updater.should_stop = lambda: True         # they closed the window
        updater.report = say
        try:
            job()
            try:
                p.stdin.write("100\n")
                p.stdin.close()
            except (BrokenPipeError, OSError, ValueError):
                pass
            p.wait()
            return True
        except Exception as e:  # noqa: BLE001
            from .update import words_for
            message = words_for(e)
            try:
                p.stdin.close()
            except (BrokenPipeError, OSError):
                pass
            p.terminate()
            p.wait()
        if updater.should_stop():
            return False
        r = subprocess.run(["zenity", "--question", f"--title={TITLE}", "--width=420", f"--text={message}",
                            "--ok-label=Try again", "--cancel-label=Close"], stderr=subprocess.DEVNULL)
        if r.returncode != 0:
            return False


def _kdialog_window(job, updater):
    qdbus = shutil.which("qdbus6") or shutil.which("qdbus-qt6") or shutil.which("qdbus")
    while True:
        ref = None
        if qdbus:
            r = subprocess.run(["kdialog", "--title", TITLE, "--progressbar", HEADING, "100"], capture_output=True, text=True)
            ref = r.stdout.split() if r.returncode == 0 and len(r.stdout.split()) == 2 else None

        def say(info):
            if ref:
                subprocess.run([qdbus, *ref, "Set", "", "value", str(int(overall(info) * 100))], capture_output=True)
                subprocess.run([qdbus, *ref, "setLabelText", info.get("text") or HEADING], capture_output=True)
        updater.report = say
        try:
            job()
            if ref:
                subprocess.run([qdbus, *ref, "close"], capture_output=True)
            return True
        except Exception as e:  # noqa: BLE001
            from .update import words_for
            message = words_for(e)
            if ref:
                subprocess.run([qdbus, *ref, "close"], capture_output=True)
        r = subprocess.run(["kdialog", "--title", TITLE, "--yesno", message, "--yes-label", "Try again", "--no-label", "Close"])
        if r.returncode != 0:
            return False


def _terminal(job, updater):
    import sys
    last = [None]

    def say(info):
        line = f"{info.get('text')}{' (' + detail(info) + ')' if detail(info) else ''}"
        if line != last[0] and (info.get("step") != "downloading" or int(overall(info) * 100) % 5 == 0):
            print(line, file=sys.stderr, flush=True)
            last[0] = line
    updater.report = say
    try:
        job()
        return True
    except Exception as e:  # noqa: BLE001
        from .update import words_for
        print(words_for(e), file=sys.stderr)
        return False


def ask(question, yes, no):
    """A yes-or-no question: True or False, or None when there is no way to ask it on this desktop."""
    if not has_display():
        return None
    gtk = _gtk()
    if gtk:
        Gtk, GLib = gtk
        answer = {"yes": False}
        app = Gtk.Application(application_id=None)

        def activate(app):
            win = Gtk.ApplicationWindow(application=app, title=TITLE)
            win.set_resizable(False)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
            for side in ("top", "bottom", "start", "end"):
                getattr(box, f"set_margin_{side}")(24)
            label = Gtk.Label(label=question, xalign=0, wrap=True)
            label.set_max_width_chars(50)
            box.append(label)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.END)
            b_no, b_yes = Gtk.Button(label=no), Gtk.Button(label=yes)
            b_yes.add_css_class("suggested-action")
            row.append(b_no)
            row.append(b_yes)
            box.append(row)
            win.set_child(box)

            def done(value):
                answer["yes"] = value
                win.close()
                app.quit()
            b_yes.connect("clicked", lambda *_: done(True))
            b_no.connect("clicked", lambda *_: done(False))
            win.present()
            b_yes.grab_focus()
        app.connect("activate", activate)
        app.run([])
        return answer["yes"]
    if shutil.which("zenity"):
        return subprocess.run(["zenity", "--question", f"--title={TITLE}", "--width=420", f"--text={question}",
                               f"--ok-label={yes}", f"--cancel-label={no}"], stderr=subprocess.DEVNULL).returncode == 0
    if shutil.which("kdialog"):
        return subprocess.run(["kdialog", "--title", TITLE, "--yesno", question, "--yes-label", yes, "--no-label", no]).returncode == 0
    return None
