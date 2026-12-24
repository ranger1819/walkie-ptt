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
    def play(self, data):
        if self._track is None:
            size = max(self.AudioTrack.getMinBufferSize(
                RATE, CHANNEL_OUT_MONO, ENCODING_PCM_16BIT), CHUNK * 4)
            track = self.AudioTrack(STREAM_MUSIC, RATE, CHANNEL_OUT_MONO,
                                    ENCODING_PCM_16BIT, size, MODE_STREAM)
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


_multicast_lock = None


def acquire_wifi_lock():
    """Ask Android not to filter broadcast packets on Wi-Fi."""
    global _multicast_lock
    try:
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        Context = autoclass("android.content.Context")
        ctx = PythonActivity.mActivity.getApplicationContext()
        wifi = cast("android.net.wifi.WifiManager",
                    ctx.getSystemService(Context.WIFI_SERVICE))
        lock = wifi.createMulticastLock("walkieptt")
        lock.setReferenceCounted(False)
        lock.acquire()
        _multicast_lock = lock
    except Exception:
        pass


def release_wifi_lock():
    global _multicast_lock
    lock, _multicast_lock = _multicast_lock, None
    if lock is not None:
        try:
            lock.release()
        except Exception:
            pass
