import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import geo
from pttcore import Core
from test_core import FakeAudio

# known distance: 0.001 deg latitude is about 111.2 m
d = geo.distance_m(41.8800, -87.6300, 41.8810, -87.6300)
assert 110 < d < 112.5, d
assert geo.compass(41.88, -87.63, 41.89, -87.63) == "N"
assert geo.compass(41.88, -87.63, 41.88, -87.62) == "E"
assert geo.compass(41.88, -87.63, 41.87, -87.64) == "SW"
# Chicago -> Milwaukee is about 130 km
d = geo.distance_m(41.8781, -87.6298, 43.0389, -87.9065)
assert 128000 < d < 133000, d
print(geo.fmt_distance(35), "|", geo.fmt_distance(111.2), "|", geo.fmt_distance(2500))
me = (41.8800, -87.6300, 5.0, time.time())
cases = {
 "connected, both fixes": (me, {"peers": 1, "peer_pos": [41.8810, -87.6300, 6.0, 3], "last_heard_ago": 0.2}),
 "connected, very close": (me, {"peers": 1, "peer_pos": [41.88003, -87.6300, 6.0, 3], "last_heard_ago": 0.2}),
 "connected, stale peer": (me, {"peers": 1, "peer_pos": [41.8810, -87.6310, 6.0, 240], "last_heard_ago": 0.2}),
 "connected, no own gps": (None, {"peers": 1, "peer_pos": [41.8810, -87.63, 6.0, 3], "last_heard_ago": 0.2}),
 "connected, no peer gps": (me, {"peers": 1, "peer_pos": None, "last_heard_ago": 0.2}),
 "offline, last known": (me, {"peers": 0, "peer_pos": [41.8790, -87.6285, 6.0, 250], "last_heard_ago": 245}),
 "offline, no gps ever": (me, {"peers": 0, "peer_pos": None, "last_heard_ago": 30}),
 "never connected": (me, {"peers": 0, "peer_pos": None, "last_heard_ago": None}),
}
for name, (fix, info) in cases.items():
    print("%-24s -> %r" % (name, geo.describe(fix, info)))
assert geo.describe(*cases["never connected"]) == ""
assert "very close" in geo.describe(*cases["connected, very close"])
assert "to the N" in geo.describe(*cases["connected, both fixes"])
assert "Last known spot" in geo.describe(*cases["offline, last known"])

# positions travel between two engines and survive the disconnect
pa, pb = 50831, 50832
a = Core(FakeAudio(1), port=pa, broadcast_addrs=lambda: ["127.0.0.1"])
b = Core(FakeAudio(2), port=pb, broadcast_addrs=lambda: ["127.0.0.1"])
o = b._send
b._send = lambda t, p, addr: o(t, p, ("127.0.0.1", pa) if addr == ("127.0.0.1", pb) else addr)
a.set_position(41.8800, -87.6300, 5.0)
b.set_position(41.8810, -87.6300, 6.0, time.time() - 20)
a.start(); b.start(); time.sleep(2.5)
ia, ib = a.info(), b.info()
assert ia["peers"] == 1 and abs(ia["peer_pos"][0] - 41.8810) < 1e-9 and 19 <= ia["peer_pos"][3] <= 24, ia
assert abs(ib["peer_pos"][1] + 87.63) < 1e-9 and ib["peer_pos"][2] == 5.0, ib
b.stop(); time.sleep(0.6)
ia = a.info()
assert ia["peers"] == 0 and ia["peer_pos"] is not None and ia["last_heard_ago"] < 2, ia
print("after disconnect:", repr(geo.describe(a.my_pos, ia)))
a.stop()
print("ALL OK")
