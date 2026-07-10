#!/bin/bash
set -e

# Common variables
if [ ! -f ./build_config.sh ]; then
    echo "Error: build_config.sh not found in current directory"
    exit 1
fi
source ./build_config.sh

# Cross-compiler for aarch64
CC="aarch64-linux-gnu-gcc"
STRIP="aarch64-linux-gnu-strip"

# Libraries (cross-compiler will find its own versions)
LIBS="-lm -lpthread -ldl"

# Output filename - indicate ARM64
OUTPUT="${OUT_DIR}/audiodsp_linux_arm64.so"

# Check if compiler exists
if ! command -v "$CC" >/dev/null 2>&1; then
    echo "$CC not found!"
    exit 1
fi

# Create output directory if missing
if ! test -d "$OUT_DIR"; then
    mkdir -p "$OUT_DIR"
fi

# Compile
$CC $CFLAGS $DEFINES -I. $SOURCES $LIBS -o $OUTPUT

# Optional: strip using the cross‑strip tool
$STRIP $OUTPUT

echo "Built: $OUTPUT"

