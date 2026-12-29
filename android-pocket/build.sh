#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
BT=${BUILD_TOOLS:-"$ANDROID_HOME/build-tools/35.0.0"}
JAR=${ANDROID_JAR:-"$ANDROID_HOME/platforms/android-35/android.jar"}
D=$(mktemp -d)
trap 'rm -rf "$D"' EXIT
mkdir "$D"/{classes,gen}
"$BT/aapt2" compile --dir res -o "$D/res.zip"
"$BT/aapt2" link -I "$JAR" --manifest AndroidManifest.xml --java "$D/gen" -o "$D/app.apk" "$D/res.zip"
java -m jdk.compiler/com.sun.tools.javac.Main -encoding UTF-8 -source 8 -target 8 -bootclasspath "$JAR:$BT/core-lambda-stubs.jar" -d "$D/classes" $(find src "$D/gen" -name '*.java')
"$BT/d8" --min-api 26 --lib "$JAR" --output "$D" $(find "$D/classes" -name '*.class')
(cd "$D" && zip -q app.apk classes.dex)
"$BT/zipalign" -f 4 "$D/app.apk" "$D/aligned.apk"
"$BT/apksigner" sign --ks "$KEYSTORE" --ks-pass env:STORE_PASSWORD --out Trinity-Pocket.apk "$D/aligned.apk"
"$BT/apksigner" verify --verbose Trinity-Pocket.apk
"$BT/aapt" dump badging Trinity-Pocket.apk |head -20 || true
