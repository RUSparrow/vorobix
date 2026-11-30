#!/bin/bash
# Самопроверка Android-версии в эмуляторе (GitHub Actions): ставит APK, открывает тестовые видео,
# снимает экран и забирает отчёт selftest.json.
set -x
PKG=io.github.rusparrow.vlcmodern
APK=android/app/build/outputs/apk/debug/app-debug.apk
mkdir -p out
adb install -r -g "$APK"
adb shell mkdir -p /sdcard/Movies/Valorant
adb push testmedia/wide.mp4 /sdcard/Movies/Valorant/wide.mp4
adb push testmedia/vertical.mp4 /sdcard/Movies/Valorant/vertical.mp4
# файлы, загруженные через adb, Android индексирует не сразу — просим проиндексировать
adb shell content call --uri content://media --method scan_volume --arg external_primary || true
sleep 8
adb shell am start -W -n $PKG/.MainActivity
sleep 8
adb exec-out screencap -p > out/android-home.png
adb shell am force-stop $PKG
for v in wide vertical; do
  adb shell rm -f /sdcard/Android/data/$PKG/files/selftest.json
  adb shell am start -W -a android.intent.action.VIEW -d "file:///sdcard/Movies/Valorant/$v.mp4" -t video/mp4 \
    -n $PKG/.PlayerActivity --ez selftest true
  sleep 3
  adb exec-out screencap -p > out/android-$v-controls.png
  sleep 7
  adb exec-out screencap -p > out/android-$v-playing.png
  sleep 5
  adb pull /sdcard/Android/data/$PKG/files/selftest.json out/android-$v.json || echo "no selftest for $v"
  cat out/android-$v.json || true
  adb shell am force-stop $PKG
done
adb logcat -d -s VLC:* libvlc:* AndroidRuntime:* > out/logcat.txt || true
