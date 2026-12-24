[app]
title = Walkie PTT
package.name = walkieptt
package.domain = org.ranger1819
source.dir = .
source.include_exts = py
source.exclude_dirs = tests, bin, .github, .buildozer
version = 0.4

# charset-normalizer is pinned to a pure-Python release: newer ones ship
# Android-specific files that the build tool cannot install yet.
# (spelled with an underscore on purpose: the build tool only recognises
# the pin that way)
requirements = python3,kivy,pyjnius,charset_normalizer==2.1.1

orientation = portrait
fullscreen = 0

android.permissions = INTERNET,RECORD_AUDIO,ACCESS_WIFI_STATE,ACCESS_NETWORK_STATE,CHANGE_WIFI_MULTICAST_STATE,WAKE_LOCK,FOREGROUND_SERVICE,POST_NOTIFICATIONS,ACCESS_FINE_LOCATION,ACCESS_COARSE_LOCATION
# keeps listening when the app is closed
services = Walkie:service.py:foreground:sticky
android.minapi = 24
# 64-bit phones (almost everything since ~2018).
# For an older 32-bit phone use: arm64-v8a, armeabi-v7a
android.archs = arm64-v8a
android.accept_sdk_license = True
android.debug_artifact = apk

[buildozer]
log_level = 2
warn_on_root = 0
