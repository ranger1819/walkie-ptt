# Walkie PTT

Offline push-to-talk for Android. Phones on the same Wi-Fi or hotspot find each
other automatically; hold the button to talk. No internet is used.

- `main.py` - screen (Kivy)
- `pttcore.py` - discovery and audio streaming over local UDP
- `androidaudio.py` - Android microphone/speaker access
- `.github/workflows/build.yml` - builds the APK on every push and publishes it
  under Releases as `walkie-ptt.apk`
