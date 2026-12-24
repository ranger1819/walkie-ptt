"""PC test: fixed (internet) addresses, and no double-counting a phone that is
reachable both directly and over the internet."""
import os, socket, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pttcore
from pttcore import CHUNK, Core, MAGIC, T_HELLO, T_AUDIO
from test_core import FakeAudio
pttcore.FIXED_BEACON_EVERY = 1

# 1) no local discovery at all (broadcast goes nowhere): only fixed addresses
pa, pb = 50841, 50842
a_audio, b_audio = FakeAudio(1), FakeAudio(2)
nowhere = lambda: []
both = [("127.0.0.1", pa), ("127.0.0.1", pb)]          # same list on both phones
a = Core(a_audio, port=pa, broadcast_addrs=nowhere, fixed_peers=both)
b = Core(b_audio, port=pb, broadcast_addrs=nowhere, fixed_peers=both)
a.start(); b.start(); time.sleep(2.5)
assert a.peer_count() == 1 and b.peer_count() == 1, (a.peers, b.peers)
assert a.link() == "internet" and a.info()["link"] == "internet"
a.start_talking(); time.sleep(0.8); a.stop_talking(); time.sleep(0.4)
assert len(b_audio.played) >= 12 and a_audio.played == []
print("fixed addresses only: connected over 'internet', audio ok:", len(b_audio.played))

# 2) the same phone B also shows up on a second, local address -> still ONE
#    phone, audio goes out once, and the local path is preferred
lan = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); lan.bind(("127.0.0.1", 0)); lan.settimeout(0.2)
def lan_hello(): lan.sendto(MAGIC + bytes([T_HELLO]) + b.my_id, ("127.0.0.1", pa))
lan_hello(); time.sleep(0.3)
assert a.peer_count() == 1, a.peers
assert a.peer_list() == [lan.getsockname()] and a.link() == "direct", (a.peer_list(), a.link())
n_before = len(b_audio.played)
a.start_talking()
got = 0; end = time.time() + 1.0
while time.time() < end:
    lan_hello()
    try:
        d, _ = lan.recvfrom(4096)
        got += d[4] == T_AUDIO
    except socket.timeout:
        pass
a.stop_talking(); time.sleep(0.3)
assert got >= 12, got
assert len(b_audio.played) == n_before, "audio was also sent over the internet path"
print("same phone on two paths: counted once, audio sent once on the direct path:", got)

# 3) local path disappears -> falls back to the internet address by itself
time.sleep(4.6)
assert a.peer_count() == 1 and a.link() == "internet", (a.peers, a.link())
print("direct path lost: fell back to internet ok")

# 4) internet peer goes silent (no goodbye) -> dropped after the longer timeout
pttcore.FIXED_TIMEOUT = 3.0
b._running = False; time.sleep(4.5)
assert a.peer_count() == 0, a.peers
print("silent peer dropped ok")
a.stop(); lan.close()
print("ALL OK")
