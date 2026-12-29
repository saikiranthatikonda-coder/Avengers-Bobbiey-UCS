#!/bin/bash
# Builds the engine of the AI on the phone (llama.cpp, MIT) for Android, and with "host" for this machine, where android/test/ChatTest.java talks to it.
#   android/native.sh <out folder> arm64-v8a|x86_64|host …        runs on GitHub's machines
set -euo pipefail
cd "$(dirname "$0")"; mkdir -p "$1"; OUT="$(cd "$1" && pwd)"; shift
TAG=v1.2.0; SHA=7b923e60af99239b876f33c192b736623ab573cf; SRC="$OUT/llama.cpp"
[ -d "$SRC" ] || git clone -q --depth 1 --branch "$TAG" https://github.com/ggml-org/llama.cpp "$SRC"
[ "$(git -C "$SRC" rev-parse 'HEAD^{commit}')" = "$SHA" ] || { echo "error: llama.cpp is not the pinned $TAG"; exit 1; }
BASE=(-G Ninja -DCMAKE_BUILD_TYPE=Release "-DLLAMA_DIR=$SRC" -DBUILD_SHARED_LIBS=ON -DLLAMA_BUILD_IS_DEV=OFF -DLLAMA_BUILD_COMMON=OFF -DLLAMA_OPENSSL=OFF -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON -DGGML_OPENMP=OFF -DGGML_LLAMAFILE=OFF)
for ABI in "$@"; do
  rm -rf "$OUT/lib/$ABI"; mkdir -p "$OUT/lib/$ABI"
  if [ "$ABI" = host ]; then cmake -S native -B "$OUT/b-host" "${BASE[@]}" > "$OUT/cmake-host.log"; cmake --build "$OUT/b-host" --target brain; find "$OUT/b-host" -name 'lib*.so*' -exec cp -a {} "$OUT/lib/host/" \;; continue; fi
  NDK=$(ls -d "$ANDROID_HOME"/ndk/29.* | sort -V | tail -1); T="$NDK/toolchains/llvm/prebuilt/linux-x86_64"      # 29 lays out for 16 KB pages by itself
  cmake -S native -B "$OUT/b-$ABI" "${BASE[@]}" "-DCMAKE_TOOLCHAIN_FILE=$NDK/build/cmake/android.toolchain.cmake" "-DANDROID_ABI=$ABI" -DANDROID_PLATFORM=android-26 -DANDROID_STL=c++_shared > "$OUT/cmake-$ABI.log"
  cmake --build "$OUT/b-$ABI" --target brain
  L="$OUT/lib/$ABI"; find "$OUT/b-$ABI" -name 'lib*.so' -exec cp {} "$L/" \;
  cp "$T/sysroot/usr/lib/$([ "$ABI" = arm64-v8a ] && echo aarch64 || echo x86_64)-linux-android/libc++_shared.so" "$L/"
  if [ "$ABI" = arm64-v8a ]; then rm -f "$L"/libggml-cpu-android_armv9.2*.so; for v in 8.0_1 8.2_1 8.2_2 8.6_1 9.0_1; do [ -f "$L/libggml-cpu-android_armv$v.so" ] || { echo "error: the code for armv$v is missing"; exit 1; }; done      # SME only when a real phone was tried
    mkdir -p "$OUT/lib/armeabi-v7a"; echo 'int bucs_none;' | "$T/bin/clang" --target=armv7a-linux-androideabi26 -shared -nostdlib -Wl,-soname,libnone.so -x c - -o "$OUT/lib/armeabi-v7a/libnone.so"      # else Android would not install the app on 32-bit phones at all
  else for f in "$L"/libggml-cpu-*.so; do case "$f" in *-x64.so|*-sse42.so|*-haswell.so) ;; *) rm "$f";; esac; done; [ -f "$L/libggml-cpu-x64.so" ] && [ -f "$L/libggml-cpu-haswell.so" ] || { echo "error: the code for x86 is missing"; exit 1; }; fi
  "$T/bin/llvm-strip" --strip-unneeded "$L"/*.so
  for f in "$L"/*.so; do "$T/bin/llvm-objdump" -p "$f" | awk '/LOAD/{split($NF,a,"[*][*]"); if (a[2]+0<14) bad=1} END{exit bad}' || { echo "error: not laid out for 16 KB pages: $f"; exit 1; }; done
  echo "native: $ABI $(du -ck "$L"/*.so | tail -1 | cut -f1) KB: $(cd "$L" && ls | tr '\n' ' ')"
done
