"""Fixed private addresses of the phones (from the Tailscale app).

With these the phones reach each other over the internet at any distance.
The same list goes on every phone; a phone ignores its own entry.
To add or change a phone, edit this list and rebuild.
"""
FIXED_PEERS = [
    "100.90.148.38",    # ds-s25
    "100.74.165.80",    # pixel-10-pro-1
]
