
[app]

title = MIKA Trade
package.name = mika
package.domain = org.mika

source.dir = .
source.include_exts = py,json,png,jpg,wav

version = 1.0

requirements = python3,kivy,kivymd,requests,arabic-reshaper,python-bidi==0.4.2,plyer,certifi,openssl,sqlite3

icon.filename = icon.png

orientation = portrait

fullscreen = 0

[buildozer]

log_level = 2
warn_on_root = 1

[app:android]

android.api = 33
android.build_tools_version = 33.0.2
android.minapi = 26

android.archs = arm64-v8a, armeabi-v7a

android.accept_sdk_license = True

