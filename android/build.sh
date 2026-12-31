#!/bin/bash
# Builds the Android app with the SDK's own tools: no Gradle, no Java libraries. Runs on GitHub's machines (.github/workflows/android.yml).
#   android/build.sh <out folder> <folder of android/native.sh>        needs ANDROID_HOME and Java 17
set -euo pipefail
cd "$(dirname "$0")"; OUT="${1:-out}"; NATIVE="${2:-native-out}"; rm -rf "$OUT"; mkdir -p "$OUT/classes" "$OUT/assets" "$OUT/dex" "$OUT/gen"
BT=$(ls -d "$ANDROID_HOME"/build-tools/3[5-9]* | sort -V | tail -1); PF=$(ls -d "$ANDROID_HOME"/platforms/android-3[56]* | sort -V | head -1); JAR="$PF/android.jar"
VERSION=$(tr -d '[:space:]' < ../VERSION); CODE=$(echo "$VERSION" | awk -F. '{print $1*10000+$2*100+$3}'); echo "BUCS $VERSION ($CODE) · $(basename "$BT") · $(basename "$PF")"
# letters (Open Font License, licence texts included), land shapes, and the list of sections as the PC defines it
F=https://raw.githubusercontent.com/google/fonts/main/ofl
curl -fsSL --retry 5 --retry-all-errors --connect-timeout 20 "$F/orbitron/Orbitron%5Bwght%5D.ttf" -o "$OUT/assets/orbitron-all.ttf"; curl -fsSL --retry 5 --retry-all-errors --connect-timeout 20 "$F/orbitron/OFL.txt" -o "$OUT/assets/orbitron-OFL.txt"
curl -fsSL --retry 5 --retry-all-errors --connect-timeout 20 "$F/rajdhani/Rajdhani-Medium.ttf" -o "$OUT/assets/rajdhani-medium.ttf"; curl -fsSL --retry 5 --retry-all-errors --connect-timeout 20 "$F/rajdhani/Rajdhani-Bold.ttf" -o "$OUT/assets/rajdhani-bold.ttf"; curl -fsSL --retry 5 --retry-all-errors --connect-timeout 20 "$F/rajdhani/OFL.txt" -o "$OUT/assets/rajdhani-OFL.txt"
python3 -m fontTools.varLib.instancer "$OUT/assets/orbitron-all.ttf" wght=700 -o "$OUT/assets/orbitron.ttf" -q; rm "$OUT/assets/orbitron-all.ttf"
cp notices.txt "$OUT/assets/notices.txt"; cp ../static/vendor/land-110m.json "$OUT/assets/land.json"; (cd .. && python3 -c "import json, mobilesections as m; print(json.dumps(m.listing()))") > "$OUT/assets/sections.json"
"$BT/aapt2" compile --dir res -o "$OUT/res.zip"
"$BT/aapt2" link -I "$JAR" --manifest AndroidManifest.xml --java "$OUT/gen" -A "$OUT/assets" --min-sdk-version 26 --target-sdk-version 35 --version-code "$CODE" --version-name "$VERSION" -o "$OUT/base.apk" "$OUT/res.zip"
javac -Xlint:all,-options,-serial,-deprecation -source 17 -target 17 -XDstringConcat=inline -encoding UTF-8 -classpath "$JAR" -d "$OUT/classes" $(find src "$OUT/gen" -name '*.java')
javac -encoding UTF-8 -classpath "$OUT/classes" -d "$OUT/test" test/WordsTest.java      # on a line of its own: a failure must end the build
java -cp "$OUT/classes:$OUT/test" app.bucs.WordsTest
javac -encoding UTF-8 -classpath "$OUT/classes" -d "$OUT/test" test/ChatTest.java test/PullTest.java test/PairTest.java test/MoodTest.java test/SkyTest.java
java -cp "$OUT/classes:$OUT/test" app.bucs.ChatTest
java -cp "$OUT/classes:$OUT/test" app.bucs.PullTest
java -cp "$OUT/classes:$OUT/test" app.bucs.PairTest
java -cp "$OUT/classes:$OUT/test" app.bucs.MoodTest
java -cp "$OUT/classes:$OUT/test" app.bucs.SkyTest ../tests/fixtures/sky/gfs_phone.csv ../tests/fixtures/sky/phone_expected.txt ../tests/fixtures/sky/air_pune.txt ../tests/fixtures/sky/dwd_london.json ../tests/fixtures/sky/dwd_bengaluru.json ../tests/fixtures/sky/phone_second.txt      # the phone's forecast is the PC's
"$BT/d8" --release --min-api 26 --lib "$JAR" --output "$OUT/dex" $(find "$OUT/classes" -name '*.class')
# the same sentences once more on Android itself: its patterns are read by another engine (ICU) than Java's on this machine
"$BT/d8" --min-api 26 --lib "$JAR" --output "$OUT/words.jar" $(find "$OUT/classes" "$OUT/test" -name '*.class' ! -name 'PullTest*')
(cd "$OUT/dex" && zip -q -X ../base.apk classes.dex)
for l in arm64-v8a/libbrain.so x86_64/libbrain.so armeabi-v7a/libnone.so; do [ -f "$NATIVE/lib/$l" ] || { echo "error: $l is not in $NATIVE"; exit 1; }; done      # phones; and Chromebooks and the emulator that tries it
mkdir "$OUT/n"; cp -r "$NATIVE/lib" "$OUT/n/lib"; rm -rf "$OUT/n/lib/host"; (cd "$OUT/n" && zip -q -X -9 -r ../base.apk lib)
"$BT/zipalign" -f -p 4 "$OUT/base.apk" "$OUT/bucs-unsigned.apk"; ls -l "$OUT/bucs-unsigned.apk"
