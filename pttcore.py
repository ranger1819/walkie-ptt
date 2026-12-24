"""Push-to-talk engine: finds other phones on the same Wi-Fi/hotspot and
streams microphone audio to them while the talk button is held.

No internet is used. Everything travels over the local network as UDP.
This file has no Kivy or Android imports so it can be tested on a PC.
"""
import os
import queue
import socket
import struct
import threading
import time

PORT = 50707
MAGIC = b"PTK1"
T_HELLO, T_AUDIO, T_BYE = 0, 1, 2
HEADER_LEN = len(MAGIC) + 1 + 4

RATE = 16000          # samples per second, 16-bit mono
CHUNK = 1280          # bytes per packet = 40 ms of audio
PEER_TIMEOUT = 4.0    # seconds without a packet before a phone is dropped
FIXED_TIMEOUT = 10.0  # same, for the fixed internet addresses
FIXED_BEACON_EVERY = 3    # announce to fixed addresses every N seconds
                          # (kept low-rate to spare battery and mobile data)
RX_ACTIVE_WINDOW = 0.4
POS_FMT = "!ddfH"      # latitude, longitude, accuracy (m), age of fix (s)
POS_LEN = struct.calcsize(POS_FMT)


class NullAudio:
    """Stand-in used off Android: records silence, discards playback."""

    def mic_open(self):
        return True

    def mic_read(self, nbytes):
        time.sleep(nbytes / 2.0 / RATE)
        return bytes(nbytes)

    def mic_close(self):
        pass

    def play(self, data):
        pass

    def close(self):
        pass

    def thread_done(self):
        pass


class Core:
    def __init__(self, audio=None, port=PORT, broadcast_addrs=None,
                 fixed_peers=None):
        self.audio = audio or NullAudio()
        self.port = port
        # function returning the list of broadcast IPs to announce on
        self._broadcast_addrs = broadcast_addrs or (lambda: ["255.255.255.255"])
        self.my_id = os.urandom(4)
        # fixed addresses to try besides searching the local network;
        # entries are "ip" or (ip, port)
        self.fixed = set((p, port) if isinstance(p, str) else tuple(p)
                         for p in (fixed_peers or []))
        # one entry per phone, keyed by its id, so a phone reachable both
        # directly and over the internet is not counted (or played) twice:
        # id -> {(ip, port): last time heard on that address}
        self.peers = {}
        self._talking = False
        self._relay_until = 0.0
        self.last_rx_audio = 0.0
        self.error = ""
        self.my_pos = None         # (lat, lon, accuracy, time of fix)
        self.peer_pos = None       # same, for the phone heard most recently
        self.last_heard = 0.0      # last time any other phone was heard
        # optional hook called with the seconds of silence before a new
        # incoming message starts playing; it may block (e.g. to ring)
        self.before_message = None
        self._lock = threading.Lock()
        self._play_q = queue.Queue(maxsize=750)  # about 30 seconds
        self._running = False
        self._sock = None
        self._threads = []
        self._talk_thread = None

    # ---- lifecycle -------------------------------------------------------
    def start(self):
        if self._running:
            return
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.bind(("", self.port))
        s.settimeout(0.5)
        self._sock = s
        self._running = True
        for fn in (self._rx_loop, self._beacon_loop, self._play_loop):
            t = threading.Thread(target=fn, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self):
        if not self._running:
            return
        self.stop_talking()
        for addr in self._all_addrs():
            self._send(T_BYE, b"", addr)
        self._running = False
        for t in self._threads:
            t.join(timeout=1.5)
        self._threads = []
        try:
            self._sock.close()
        except OSError:
            pass
        self.audio.close()

    # ---- state for the screen -------------------------------------------
    def _best_addr(self, addrs):
        """Prefer the direct local address over the internet one."""
        local = [a for a in addrs if a not in self.fixed]
        pool = local or list(addrs)
        return max(pool, key=lambda a: addrs[a])

    def peer_list(self):
        """One address per connected phone: where to send its audio."""
        with self._lock:
            return [self._best_addr(addrs) for addrs in self.peers.values() if addrs]

    def _all_addrs(self):
        with self._lock:
            return [a for addrs in self.peers.values() for a in addrs]

    def peer_count(self):
        with self._lock:
            return len(self.peers)

    def link(self):
        """'direct', 'internet' or '' - how the phones are connected."""
        addrs = self.peer_list()
        if not addrs:
            return ""
        return "internet" if all(a in self.fixed for a in addrs) else "direct"

    def receiving(self):
        return (time.time() - self.last_rx_audio) < RX_ACTIVE_WINDOW

    def set_position(self, lat, lon, acc, when=None):
        self.my_pos = (lat, lon, acc, when or time.time())

    def info(self):
        """Everything the screen shows, as plain data."""
        now = time.time()
        pos = self.peer_pos
        return {
            "peers": self.peer_count(),
            "link": self.link(),
            "receiving": self.receiving(),
            "error": self.error,
            "peer_pos": [pos[0], pos[1], pos[2], now - pos[3]] if pos else None,
            "last_heard_ago": (now - self.last_heard) if self.last_heard else None,
        }

    def _hello_payload(self):
        pos = self.my_pos
        if not pos:
            return b""
        age = int(min(65535, max(0, time.time() - pos[3])))
        return struct.pack(POS_FMT, pos[0], pos[1], pos[2], age)

    # ---- talking ---------------------------------------------------------
    @property
    def talking(self):
        return self._talking or time.time() < self._relay_until

    def send_audio(self, data):
        """Send one chunk of microphone audio to every known phone."""
        targets = self.peer_list()
        if not targets:
            targets = [(ip, self.port) for ip in self._broadcast_addrs()]
        for addr in targets:
            self._send(T_AUDIO, data, addr)

    def relay_audio(self, data):
        """Audio recorded elsewhere (the app screen) and handed to us to send."""
        self._relay_until = time.time() + 0.3
        self.send_audio(data)

    def start_talking(self):
        if self._talking or not self._running:
            return
        self._talking = True
        self._talk_thread = threading.Thread(target=self._talk_loop, daemon=True)
        self._talk_thread.start()

    def stop_talking(self):
        self._talking = False
        t = self._talk_thread
        if t is not None and t is not threading.current_thread():
            t.join(timeout=1.0)
        self._talk_thread = None

    def _talk_loop(self):
        try:
            if not self.audio.mic_open():
                self.error = "Microphone not available"
                self._talking = False
                return
            self.error = ""
            while self._talking and self._running:
                data = self.audio.mic_read(CHUNK)
                if data:
                    self.send_audio(data)
        except Exception as exc:            # keep the app alive on audio errors
            self.error = "Mic error: %s" % exc
            self._talking = False
        finally:
            try:
                self.audio.mic_close()
            except Exception:
                pass
            self.audio.thread_done()

    # ---- network ---------------------------------------------------------
    def _send(self, ptype, payload, addr):
        try:
            self._sock.sendto(MAGIC + bytes([ptype]) + self.my_id + payload, addr)
        except OSError:
            pass  # e.g. no route for 255.255.255.255 on a hotspot host

    def _beacon_loop(self):
        tick = 0
        while self._running:
            now = time.time()
            with self._lock:
                for pid in list(self.peers):
                    addrs = self.peers[pid]
                    for a in [a for a, seen in addrs.items() if now - seen > (
                            FIXED_TIMEOUT if a in self.fixed else PEER_TIMEOUT)]:
                        del addrs[a]
                    if not addrs:
                        del self.peers[pid]
                known = [a for addrs in self.peers.values() for a in addrs]
            try:
                bcast = [(ip, self.port) for ip in self._broadcast_addrs()]
            except Exception:
                bcast = [("255.255.255.255", self.port)]
            targets = set(bcast + [a for a in known if a not in self.fixed])
            if tick % FIXED_BEACON_EVERY == 0:
                targets |= self.fixed
            hello = self._hello_payload()
            for addr in targets:
                self._send(T_HELLO, hello, addr)
            tick += 1
            time.sleep(1.0)
        self.audio.thread_done()

    def _rx_loop(self):
        while self._running:
            try:
                data, addr = self._sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                if self._running:
                    time.sleep(0.2)
                continue
            if len(data) < HEADER_LEN or data[:4] != MAGIC:
                continue
            ptype = data[4]
            pid = data[5:9]
            if pid == self.my_id:
                continue                      # our own broadcast came back
            if ptype == T_BYE:
                with self._lock:
                    self.peers.pop(pid, None)
                continue
            now = time.time()
            with self._lock:
                addrs = self.peers.setdefault(pid, {})
                is_new = addr not in addrs
                addrs[addr] = now
            self.last_heard = now
            if is_new:
                # answer directly so discovery works even if only one
                # direction of broadcast gets through
                self._send(T_HELLO, self._hello_payload(), addr)
            if ptype == T_HELLO and len(data) >= HEADER_LEN + POS_LEN:
                try:
                    lat, lon, acc, age = struct.unpack(
                        POS_FMT, data[HEADER_LEN:HEADER_LEN + POS_LEN])
                    if -90 <= lat <= 90 and -180 <= lon <= 180:
                        self.peer_pos = (lat, lon, acc, now - age)
                except struct.error:
                    pass
            if ptype == T_AUDIO and not self.talking:
                self.last_rx_audio = time.time()
                payload = data[HEADER_LEN:]
                try:
                    self._play_q.put_nowait(payload)
                except queue.Full:            # fell behind: drop the oldest
                    try:
                        self._play_q.get_nowait()
                    except queue.Empty:
                        pass
                    try:
                        self._play_q.put_nowait(payload)
                    except queue.Full:
                        pass

    def _play_loop(self):
        last_play = 0.0
        while self._running:
            try:
                data = self._play_q.get(timeout=0.5)
            except queue.Empty:
                continue
            idle = time.time() - last_play
            if self.before_message is not None and idle > 1.0:
                try:
                    self.before_message(idle)   # packets keep queuing meanwhile
                except Exception:
                    pass
            try:
                self.audio.play(data)
                last_play = time.time()
            except Exception as exc:
                self.error = "Speaker error: %s" % exc
        self.audio.thread_done()
