"""Background half of the app.

The service owns the network and the speaker so messages arrive even when
the app screen is closed. The screen talks to it over a local-only socket:
  screen -> service:  b"U"            "I am on screen" (answered with status)
                      b"A" + audio    microphone audio to send out
                      b"L" + position this phone's GPS position
  service -> screen:  JSON status
No Android imports here so this can be tested on a PC.
"""
import json
import socket
import struct
import threading
import time

CTRL_ADDR = ("127.0.0.1", 50708)
UI_VISIBLE_WINDOW = 1.5      # seconds since the last "U" from the screen
RING_MAX = 60.0              # stop ringing after this long; message is kept
LOC_FMT = "!dddd"            # latitude, longitude, accuracy, time of fix
LOC_LEN = struct.calcsize(LOC_FMT)


class ServiceLoop:
    def __init__(self, core, alert=None, ctrl_addr=CTRL_ADDR):
        self.core = core
        # alert.start() rings like a call, alert.stop_ring() goes quiet but
        # leaves the "missed" notice, alert.stop() clears everything
        self.alert = alert
        self.waiting = False             # a message is being held for the user
        self.ctrl_addr = ctrl_addr
        self.last_ui = 0.0
        self._running = False
        self._sock = None
        core.before_message = self._before_message

    def ui_visible(self):
        return (time.time() - self.last_ui) < UI_VISIBLE_WINDOW

    def _before_message(self, idle):
        """Called just before an incoming message starts playing. If the app
        is not on screen, ring like a call and hold the message until the
        user opens the app; it then plays on the loudspeaker."""
        if self.ui_visible():
            return
        self.waiting = True
        ringing = False
        try:
            if self.alert:
                self.alert.start()
                ringing = True
            started = time.time()
            while self._running and not self.ui_visible():
                if ringing and time.time() - started > RING_MAX:
                    self.alert.stop_ring()
                    ringing = False
                time.sleep(0.2)
        finally:
            self.waiting = False
            if self.alert:
                try:
                    self.alert.stop()
                except Exception:
                    pass
        time.sleep(0.4)                  # let the screen come up first

    def start(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(self.ctrl_addr)
        s.settimeout(0.5)
        self._sock = s
        self._running = True
        self.core.start()

    def stop(self):
        self._running = False

    def run_forever(self):
        while self._running:
            try:
                data, addr = self._sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                time.sleep(0.2)
                continue
            if not data:
                continue
            kind = data[:1]
            if kind == b"A":
                self.last_ui = time.time()
                self.core.relay_audio(data[1:])
            elif kind == b"L" and len(data) == 1 + LOC_LEN:
                lat, lon, acc, when = struct.unpack(LOC_FMT, data[1:])
                self.core.set_position(lat, lon, acc, when)
            elif kind == b"U":
                self.last_ui = time.time()
                try:
                    self._sock.sendto(json.dumps(self.core.info()).encode(), addr)
                except OSError:
                    pass
        self.core.stop()
        try:
            self._sock.close()
        except OSError:
            pass

    def run_in_thread(self):
        t = threading.Thread(target=self.run_forever, daemon=True)
        t.start()
        return t


class Remote:
    """Screen-side handle on the service. Same surface the screen needs
    from Core: peer_count(), receiving(), talking, error, start/stop_talking."""

    def __init__(self, mic, ctrl_addr=CTRL_ADDR, chunk=1280):
        self.mic = mic
        self.ctrl_addr = ctrl_addr
        self.chunk = chunk
        self.talking = False
        self.error = ""
        self._state = {"peers": 0, "link": "", "receiving": False, "error": "",
                       "peer_pos": None, "last_heard_ago": None}
        self._last_status = 0.0
        self._thread = None
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        s.setblocking(False)
        self._sock = s

    def poll(self):
        """Call a few times per second from the screen."""
        try:
            self._sock.sendto(b"U", self.ctrl_addr)
        except OSError:
            pass
        while True:
            try:
                data, _ = self._sock.recvfrom(2048)
            except (BlockingIOError, OSError):
                break
            try:
                self._state = json.loads(data.decode())
                self._last_status = time.time()
            except ValueError:
                pass

    def service_alive(self):
        return (time.time() - self._last_status) < 2.0

    def info(self):
        info = dict(self._state)
        if not self.service_alive():
            info["peers"] = 0
            info["link"] = ""
            info["receiving"] = False
        return info

    def set_position(self, lat, lon, acc, when=None):
        try:
            self._sock.sendto(
                b"L" + struct.pack(LOC_FMT, lat, lon, acc, when or time.time()),
                self.ctrl_addr)
        except OSError:
            pass

    def peer_count(self):
        return int(self._state.get("peers", 0)) if self.service_alive() else 0

    def receiving(self):
        return bool(self._state.get("receiving")) and self.service_alive()

    @property
    def service_error(self):
        return self._state.get("error", "")

    def start_talking(self):
        if self.talking:
            return
        self.talking = True
        self._thread = threading.Thread(target=self._talk_loop, daemon=True)
        self._thread.start()

    def stop_talking(self):
        self.talking = False
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(timeout=1.0)
        self._thread = None

    def _talk_loop(self):
        try:
            if not self.mic.mic_open():
                self.error = "Microphone not available"
                self.talking = False
                return
            self.error = ""
            while self.talking:
                data = self.mic.mic_read(self.chunk)
                if data:
                    try:
                        self._sock.sendto(b"A" + data, self.ctrl_addr)
                    except OSError:
                        pass
        except Exception as exc:
            self.error = "Mic error: %s" % exc
            self.talking = False
        finally:
            try:
                self.mic.mic_close()
            except Exception:
                pass
            self.mic.thread_done()

    def close(self):
        self.stop_talking()
        try:
            self._sock.close()
        except OSError:
            pass
