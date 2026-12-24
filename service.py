"""Android background service: keeps listening when the app is closed,
rings with the phone's ringtone, then plays the incoming message."""
import time

from jnius import autoclass

import androidaudio
import crashlog
from pttcore import Core
from pttservice import ServiceLoop

RING_SECONDS = 3.0


def ring():
    """Play the phone's own ringtone briefly (follows silent/vibrate mode)."""
    tone = None
    try:
        ctx = androidaudio.app_context()
        RingtoneManager = autoclass("android.media.RingtoneManager")
        uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
        tone = RingtoneManager.getRingtone(ctx, uri)
        tone.play()
        time.sleep(RING_SECONDS)
    except Exception:
        pass
    finally:
        if tone is not None:
            try:
                tone.stop()
            except Exception:
                pass


def main():
    androidaudio.acquire_locks(keep_awake=True)
    core = Core(audio=androidaudio.AndroidAudio(),
                broadcast_addrs=androidaudio.broadcast_addrs)
    loop = ServiceLoop(core, ring=ring)
    while True:
        try:
            loop.start()
            break
        except OSError:
            time.sleep(1.0)        # port still held by a previous instance
    loop.run_forever()


crashlog.install("service")
try:
    main()
except Exception:
    crashlog.record("service")
    # stay alive instead of exiting: an exit makes Android restart the
    # service in a loop and show "app keeps crashing"
    while True:
        time.sleep(60)
