[app]
title = MIKA Trade
package.name = mika
package.domain = org.mika
source.dir = .
source.include_exts = py,json,png,wav
android.add_resources = res
version = 1.0
requirements = python3,kivy,pyjnius,arabic-reshaper,python-bidi==0.4.2,six,certifi,openssl,tzdata
icon.filename = icon.png
presplash.filename = icon.png
orientation = portrait
services = Monitor:service.py:foreground:sticky
android.permissions = INTERNET,FOREGROUND_SERVICE,POST_NOTIFICATIONS,WAKE_LOCK,READ_MEDIA_AUDIO,READ_EXTERNAL_STORAGE
android.api = 33
android.minapi = 26
android.archs = arm64-v8a,armeabi-v7a
android.accept_sdk_license = True
p4a.branch = v2024.01.21
android.ndk = 25b
fullscreen = 0
