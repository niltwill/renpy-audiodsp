#!/bin/bash
set -e

# Common variables
if [ ! -f ./build_config.sh ]; then
    echo "Error: build_config.sh not found in current directory"
    exit 1
fi
source ./build_config.sh

# Minimum macOS deployment targets
ARM64_TARGET="arm64-apple-macos11"
X86_64_TARGET="x86_64-apple-macos10.12"

# Compiler (on macOS, gcc is symlinked to clang)
CC="gcc"
STRIP="strip"

# Libraries
LIBS="-lm"

# Check if compiler exists
if ! command -v "$CC" >/dev/null 2>&1; then
    echo "$CC not found!"
    exit 1
fi

# Output directory
if ! test -d "$OUT_DIR"; then
    mkdir -p "$OUT_DIR"
fi

# Build for arm64 (Apple Silicon)
echo "Building for arm64..."
ARM64_OUT="${OUT_DIR}/audiodsp_mac_arm64.dylib"
$CC $CFLAGS $DEFINES -I. -target "$ARM64_TARGET" $SOURCES $LIBS -o "$ARM64_OUT"
if [ $? -ne 0 ]; then
    echo "arm64 build failed"
    exit 1
fi

# Build for x86_64 (Intel)
echo "Building for x86_64..."
X86_64_OUT="${OUT_DIR}/audiodsp_mac_x64.dylib"
$CC $CFLAGS $DEFINES -I. -target "$X86_64_TARGET" $SOURCES $LIBS -o "$X86_64_OUT"
if [ $? -ne 0 ]; then
    echo "x86_64 build failed"
    exit 1
fi

# Combine into universal binary
UNIVERSAL_OUT="${OUT_DIR}/audiodsp_mac.dylib"
echo "Combining into universal binary: $UNIVERSAL_OUT"
lipo -create -output "$UNIVERSAL_OUT" "$ARM64_OUT" "$X86_64_OUT"
if [ $? -ne 0 ]; then
    echo "lipo combine failed"
    exit 1
fi

# Optional: strip universal binary (removes debug symbols)
$STRIP -x "$UNIVERSAL_OUT"

echo "Success! Universal library: $UNIVERSAL_OUT"

