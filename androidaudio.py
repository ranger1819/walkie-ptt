"""Android-only pieces: microphone, speaker, Wi-Fi helpers (via pyjnius)."""
import jnius
from jnius import autoclass, cast

from pttcore import RATE, CHUNK

CHANNEL_IN_MONO = 16
CHANNEL_OUT_MONO = 4
ENCODING_PCM_16BIT = 2
SOURCE_MIC = 1
SOURCE_VOICE_COMMUNICATION = 7
STREAM_MUSIC = 3
MODE_STREAM = 1
STATE_INITIALIZED = 1
USAGE_MEDIA = 1
CONTENT_TYPE_SPEECH = 1
GET_DEVICES_OUTPUTS = 2
TYPE_BUILTIN_SPEAKER = 2


class AndroidAudio:
    def __init__(self):
        self.AudioRecord = autoclass("android.media.AudioRecord")
        self.AudioTrack = autoclass("android.media.AudioTrack")
        self._rec = None
        self._track = None
        self._buf = bytearray(CHUNK)

    # ---- microphone ------------------------------------------------------
    def mic_open(self):
        size = max(self.AudioRecord.getMinBufferSize(
            RATE, CHANNEL_IN_MONO, ENCODING_PCM_16BIT), CHUNK * 4)
        for source in (SOURCE_MIC, SOURCE_VOICE_COMMUNICATION):
            rec = self.AudioRecord(source, RATE, CHANNEL_IN_MONO,
                                   ENCODING_PCM_16BIT, size)
            if rec.getState() == STATE_INITIALIZED:
                rec.startRecording()
                self._rec = rec
                return True
            rec.release()
        return False

    def mic_read(self, nbytes):
        buf = self._buf
        n = self._rec.read(buf, 0, min(nbytes, len(buf)))
        if n is None or n <= 0:
            return b""
        return bytes(buf[:n])

    def mic_close(self):
        rec, self._rec = self._rec, None
        if rec is not None:
            try:
                rec.stop()
            finally:
                rec.release()

    # ---- speaker ---------------------------------------------------------
    def _new_track(self):
        """Media-volume output, pinned to the loudspeaker (not the earpiece)."""
        size = max(self.AudioTrack.getMinBufferSize(
            RATE, CHANNEL_OUT_MONO, ENCODING_PCM_16BIT), CHUNK * 4)
        track = None
        try:
            attrs = autoclass("android.media.AudioAttributes$Builder")() \
                .setUsage(USAGE_MEDIA).setContentType(CONTENT_TYPE_SPEECH).build()
            fmt = autoclass("android.media.AudioFormat$Builder")() \
                .setSampleRate(RATE).setEncoding(ENCODING_PCM_16BIT) \
                .setChannelMask(CHANNEL_OUT_MONO).build()
            track = self.AudioTrack(attrs, fmt, size, MODE_STREAM, 0)
            if track.getState() != STATE_INITIALIZED:
                track.release()
                track = None
        except Exception:
            track = None
        if track is None:
            track = self.AudioTrack(STREAM_MUSIC, RATE, CHANNEL_OUT_MONO,
                                    ENCODING_PCM_16BIT, size, MODE_STREAM)
        try:
            Context = autoclass("android.content.Context")
            manager = cast("android.media.AudioManager",
                           app_context().getSystemService(Context.AUDIO_SERVICE))
            for device in manager.getDevices(GET_DEVICES_OUTPUTS):
                if device.getType() == TYPE_BUILTIN_SPEAKER:
                    track.setPreferredDevice(device)
                    break
        except Exception:
            pass
        return track

    def play(self, data):
        if self._track is None:
            track = self._new_track()
            track.play()
            self._track = track
        self._track.write(bytes(data), 0, len(data))

    def close(self):
        self.mic_close()
        track, self._track = self._track, None
        if track is not None:
            try:
                track.stop()
            finally:
                track.release()

    def thread_done(self):
        # every Python thread that touched Java must detach before exiting
        try:
            jnius.detach()
        except Exception:
            pass


def broadcast_addrs():
    """Broadcast address of every active network interface (Wi-Fi client
    and hotspot included), plus the generic one as a fallback."""
    addrs = set()
    try:
        NetworkInterface = autoclass("java.net.NetworkInterface")
        Collections = autoclass("java.util.Collections")
        for obj in Collections.list(NetworkInterface.getNetworkInterfaces()).toArray():
            ni = cast("java.net.NetworkInterface", obj)
            if ni.isLoopback() or not ni.isUp():
                continue
            for a in ni.getInterfaceAddresses().toArray():
                ia = cast("java.net.InterfaceAddress", a)
                b = ia.getBroadcast()
                if b is not None:
                    addrs.add(b.getHostAddress())
    except Exception:
        pass
    addrs.add("255.255.255.255")
    return list(addrs)


_locks = []


def app_context():
    """Application context, whether we run in the service or the screen."""
    try:
        svc = autoclass("org.kivy.android.PythonService").mService
        if svc is not None:
            return svc.getApplicationContext()
    except Exception:
        pass
    activity = autoclass("org.kivy.android.PythonActivity").mActivity
    return activity.getApplicationContext()


def acquire_locks(keep_awake=False):
    """Stop Android filtering Wi-Fi broadcasts; with keep_awake also keep
    Wi-Fi and the processor running while the screen is off."""
    Context = autoclass("android.content.Context")
    ctx = app_context()
    try:
        wifi = cast("android.net.wifi.WifiManager",
                    ctx.getSystemService(Context.WIFI_SERVICE))
        lock = wifi.createMulticastLock("walkieptt")
        lock.setReferenceCounted(False)
        lock.acquire()
        _locks.append(lock)
        if keep_awake:
            wlock = wifi.createWifiLock(3, "walkieptt")   # high performance
            wlock.setReferenceCounted(False)
            wlock.acquire()
            _locks.append(wlock)
    except Exception:
        pass
    if keep_awake:
        try:
            power = cast("android.os.PowerManager",
                         ctx.getSystemService(Context.POWER_SERVICE))
            wake = power.newWakeLock(1, "walkieptt:listen")  # CPU only
            wake.setReferenceCounted(False)
            wake.acquire()
            _locks.append(wake)
        except Exception:
            pass


def release_locks():
    while _locks:
        try:
            _locks.pop().release()
        except Exception:
            pass


def system_bar_insets(surface_height):
    """(top, bottom) pixels covered by the status and navigation bars when
    the app is drawn edge to edge (Android 15+); (0, 0) otherwise."""
    try:
        activity = autoclass("org.kivy.android.PythonActivity").mActivity
        view = activity.getWindow().getDecorView()
        insets = view.getRootWindowInsets()
        if insets is None:
            return None                    # not laid out yet, ask again
        if surface_height < view.getHeight() - 2:
            return (0, 0)                  # system already keeps us clear
        return (int(insets.getSystemWindowInsetTop()),
                int(insets.getSystemWindowInsetBottom()))
    except Exception:
        return (0, 0)
