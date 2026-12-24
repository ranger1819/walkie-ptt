"""Android background service: keeps listening when the app is closed,
rings with the phone's ringtone, then plays the incoming message."""
import time

from jnius import autoclass, cast

import androidaudio
import crashlog
from peers import FIXED_PEERS
from pttcore import Core
from pttservice import ServiceLoop

NOTICE_ID = 77
CHANNEL_ID = "walkie_incoming"
FLAG_IMMUTABLE = 67108864
FLAG_UPDATE_CURRENT = 134217728
IMPORTANCE_HIGH = 4


class CallAlert:
    """Rings with the phone's own ringtone, vibrates, and shows a notice
    that opens the app when tapped - like an incoming call."""

    def __init__(self):
        self._tone = None
        self._vibrator = None

    # each step is separate so one failing does not stop the others
    def start(self):
        for step in (self._start_tone, self._start_vibration):
            try:
                step()
            except Exception:
                crashlog.record("ring")
        self._notice("Incoming message - open the app to listen")

    def stop_ring(self):
        self._quiet()
        self._notice("Missed message - open the app to listen")

    def stop(self):
        self._quiet()
        try:
            self._manager().cancel(NOTICE_ID)
        except Exception:
            pass

    def _start_tone(self):
        ctx = androidaudio.app_context()
        RingtoneManager = autoclass("android.media.RingtoneManager")
        uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
        tone = RingtoneManager.getRingtone(ctx, uri)
        if tone is None:
            return
        try:
            tone.setLooping(True)          # Android 9+
        except Exception:
            pass
        tone.play()
        self._tone = tone

    def _start_vibration(self):
        Context = autoclass("android.content.Context")
        ctx = androidaudio.app_context()
        vibrator = cast("android.os.Vibrator",
                        ctx.getSystemService(Context.VIBRATOR_SERVICE))
        if vibrator is not None and vibrator.hasVibrator():
            vibrator.vibrate([0, 800, 1000], 0)      # repeat until cancelled
            self._vibrator = vibrator

    def _quiet(self):
        tone, self._tone = self._tone, None
        vibrator, self._vibrator = self._vibrator, None
        for thing, method in ((tone, "stop"), (vibrator, "cancel")):
            if thing is not None:
                try:
                    getattr(thing, method)()
                except Exception:
                    pass

    def _manager(self):
        Context = autoclass("android.content.Context")
        ctx = androidaudio.app_context()
        return cast("android.app.NotificationManager",
                    ctx.getSystemService(Context.NOTIFICATION_SERVICE))

    def _notice(self, text):
        try:
            ctx = androidaudio.app_context()
            manager = self._manager()
            Builder = autoclass("android.app.Notification$Builder")
            if autoclass("android.os.Build$VERSION").SDK_INT >= 26:
                Channel = autoclass("android.app.NotificationChannel")
                channel = Channel(CHANNEL_ID, "Incoming messages", IMPORTANCE_HIGH)
                channel.setSound(None, None)     # the ringtone is played by us
                manager.createNotificationChannel(channel)
                builder = Builder(ctx, CHANNEL_ID)
            else:
                builder = Builder(ctx)
            launch = ctx.getPackageManager().getLaunchIntentForPackage(
                ctx.getPackageName())
            pending = autoclass("android.app.PendingIntent").getActivity(
                ctx, 0, launch, FLAG_IMMUTABLE | FLAG_UPDATE_CURRENT)
            builder.setContentTitle("Walkie PTT")
            builder.setContentText(text)
            builder.setSmallIcon(ctx.getApplicationInfo().icon)
            builder.setContentIntent(pending)
            builder.setAutoCancel(True)
            builder.setCategory("call")
            manager.notify(NOTICE_ID, builder.build())
        except Exception:
            crashlog.record("notice")


def main():
    androidaudio.acquire_locks(keep_awake=True)
    core = Core(audio=androidaudio.AndroidAudio(),
                broadcast_addrs=androidaudio.broadcast_addrs,
                fixed_peers=FIXED_PEERS)
    loop = ServiceLoop(core, alert=CallAlert())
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
