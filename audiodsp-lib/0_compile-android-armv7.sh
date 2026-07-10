#!/bin/bash
set -e

# Common variables
if [ ! -f ./build_config.sh ]; then
    echo "Error: build_config.sh not found in current directory"
    exit 1
fi
source ./build_config.sh

# Check NDK path
if [ ! -d "$NDK_PATH" ]; then
    echo "Error: NDK_PATH not found: $NDK_PATH"
    exit 1
fi

# Set the target architecture triple for armeabi-v7a Android
TARGET_TRIPLE="armv7a-linux-androideabi${API_LEVEL}"

# Find the NDK's Clang compiler
CC="${NDK_PATH}/toolchains/llvm/prebuilt/${HOST_TAG}/bin/clang"

# Extra compiler flags
CFLAGS+=" -march=armv7-a"

# Libraries
# Note: '-ldl' and '-lpthread' are usually integrated into Bionic (Android's C library), and thus skipped.
LIBS="-lm"

# Output filename
OUTPUT="${OUT_DIR}/audiodsp_android_armv7.so"

# Check if compiler exists
if ! command -v "$CC" >/dev/null 2>&1; then
    echo "$CC not found!"
    exit 1
fi

# Create output directory if missing
if ! test -d "$OUT_DIR"; then
    mkdir -p "$OUT_DIR"
fi

# Pass the target triple using the -target flag
$CC $CFLAGS $DEFINES -I. -target $TARGET_TRIPLE $SOURCES $LIBS -o $OUTPUT

# Use the NDK's strip tool
${NDK_PATH}/toolchains/llvm/prebuilt/${HOST_TAG}/bin/llvm-strip $OUTPUT

echo "Built: $OUTPUT"

