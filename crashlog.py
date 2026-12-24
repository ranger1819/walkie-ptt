"""Remember the last Python error so the screen can show it."""
import os
import threading
import time
import traceback

PATH = os.path.join(os.environ.get("ANDROID_PRIVATE", "."), "walkie_last_error.txt")


def record(where, exc=None):
    try:
        text = traceback.format_exc() if exc is None else "".join(
            traceback.format_exception(type(exc), exc, exc.__traceback__))
        with open(PATH, "w") as fh:
            fh.write("%s @ %s\n%s" % (where, time.strftime("%H:%M:%S"), text))
    except Exception:
        pass


def install(where):
    """Also catch errors in background threads."""
    def hook(args):
        record(where + " thread", args.exc_value)
    threading.excepthook = hook


def take():
    """Return a short description of the last recorded error, once."""
    try:
        with open(PATH) as fh:
            lines = [ln.strip() for ln in fh.read().splitlines() if ln.strip()]
        os.remove(PATH)
    except Exception:
        return ""
    if not lines:
        return ""
    where = lines[0]
    last = lines[-1]
    place = next((ln for ln in reversed(lines) if ln.startswith("File ")), "")
    place = place.replace('File "', "").split('", ')
    spot = ""
    if len(place) == 2:
        spot = " (%s %s)" % (os.path.basename(place[0]), place[1].split(",")[0])
    return ("%s: %s%s" % (where, last, spot))[:260]
