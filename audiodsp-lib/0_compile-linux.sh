#!/bin/bash
set -e

# Common variables
if [ ! -f ./build_config.sh ]; then
    echo "Error: build_config.sh not found in current directory"
    exit 1
fi
source ./build_config.sh

# Default compiler
CC="gcc"
STRIP="strip"

# Libraries
# The -lm (math), -lpthread, and -ldl flags are required for miniaudio and the resampler.
LIBS="-lm -lpthread -ldl"

# Output filename
OUTPUT="${OUT_DIR}/audiodsp_linux_x64.so"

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

# Strip debug symbols for smaller binary (if not debugging)
$STRIP $OUTPUT

echo "Built: $OUTPUT"

