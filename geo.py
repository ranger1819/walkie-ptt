"""Distance and direction between two GPS positions, and the text shown."""
import math

EARTH_RADIUS_M = 6371000.0
STALE_AFTER = 60.0      # seconds before the other phone's position is "old"


def distance_m(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1, lon1, lat2, lon2):
    """Direction from point 1 to point 2, degrees clockwise from north."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def compass(lat1, lon1, lat2, lon2):
    """Direction from point 1 to point 2 as N, NE, E, ..."""
    bearing = bearing_deg(lat1, lon1, lat2, lon2)
    return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int((bearing + 22.5) // 45) % 8]


def fmt_distance(m):
    if m < 1000:
        feet = m * 3.28084
        feet = round(feet / 5) * 5 if feet >= 100 else round(feet)
        return "%d ft (%d m)" % (feet, round(m))
    return "%.1f mi (%.1f km)" % (m / 1609.344, m / 1000.0)


def fmt_ago(seconds):
    seconds = max(0, seconds)
    if seconds < 10:
        return "just now"
    if seconds < 90:
        return "%d s ago" % seconds
    if seconds < 5400:
        return "%d min ago" % round(seconds / 60)
    return "%.1f h ago" % (seconds / 3600)


def describe(my_fix, info):
    """One or two lines about where the other phone is.

    my_fix: (lat, lon, accuracy, time) or None
    info:   dict with peers, peer_pos [lat, lon, accuracy, age], last_heard_ago
    """
    connected = info.get("peers", 0) > 0
    peer = info.get("peer_pos")
    heard = info.get("last_heard_ago")

    if connected:
        if not my_fix:
            return "Distance: waiting for this phone's GPS\n(works best outdoors)"
        if not peer:
            return "Distance: waiting for the other phone's GPS"
        d = distance_m(my_fix[0], my_fix[1], peer[0], peer[1])
        margin = my_fix[2] + peer[2]
        if d <= margin:
            text = "Other phone: very close (within about %d m)" % max(5, round(margin))
        else:
            text = "Other phone: %s away, to the %s" % (
                fmt_distance(d), compass(my_fix[0], my_fix[1], peer[0], peer[1]))
        if peer[3] > STALE_AFTER:
            text += "\n(their position is from %s)" % fmt_ago(peer[3])
        return text

    if heard is None:
        return ""
    contact = "Last contact %s" % fmt_ago(heard)
    if not peer:
        return contact
    if not my_fix:
        return contact + "\nWaiting for GPS to show the distance"
    d = distance_m(my_fix[0], my_fix[1], peer[0], peer[1])
    return "Last known spot: %s to the %s\n%s" % (
        fmt_distance(d), compass(my_fix[0], my_fix[1], peer[0], peer[1]), contact)


def arrow_bearing(my_fix, info):
    """Bearing to the other phone (or its last known spot) for the arrow,
    or None when a direction would be meaningless: positions unknown, or
    the phones are closer together than the GPS error."""
    peer = info.get("peer_pos")
    if not my_fix or not peer:
        return None
    if info.get("peers", 0) == 0 and info.get("last_heard_ago") is None:
        return None
    d = distance_m(my_fix[0], my_fix[1], peer[0], peer[1])
    if d <= my_fix[2] + peer[2]:
        return None
    return bearing_deg(my_fix[0], my_fix[1], peer[0], peer[1])
