[app]
title = Walkie PTT
package.name = walkieptt
package.domain = org.ranger1819
source.dir = .
source.include_exts = py
source.exclude_dirs = tests, bin, .github, .buildozer
version = 0.7

# charset-normalizer is pinned to a pure-Python release: newer ones ship
# Android-specific files that the build tool cannot install yet.
# (spelled with an underscore on purpose: the build tool only recognises
# the pin that way)
requirements = python3,kivy,pyjnius,charset_normalizer==2.1.1

orientation = portrait
fullscreen = 0

android.permissions = INTERNET,RECORD_AUDIO,ACCESS_WIFI_STATE,ACCESS_NETWORK_STATE,CHANGE_WIFI_MULTICAST_STATE,WAKE_LOCK,VIBRATE,FOREGROUND_SERVICE,FOREGROUND_SERVICE_MEDIA_PLAYBACK,POST_NOTIFICATIONS,ACCESS_FINE_LOCATION,ACCESS_COARSE_LOCATION
# keeps listening when the app is closed
services = Walkie:service.py:foreground:sticky:foregroundServiceType=mediaPlayback
# Target a recent Android so new phones do not warn that the app is
# "built for an older version of Android" (the warning appears when the
# target is more than 2 levels below the phone's Android version).
android.api = 35
android.minapi = 24
# 64-bit phones (almost everything since ~2018).
# For an older 32-bit phone use: arm64-v8a, armeabi-v7a
android.archs = arm64-v8a
android.accept_sdk_license = True
android.debug_artifact = apk

[buildozer]
log_level = 2
warn_on_root = 0
