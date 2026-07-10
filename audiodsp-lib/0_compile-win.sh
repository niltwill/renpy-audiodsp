#!/bin/bash
set -e

# Common variables
if [ ! -f ./build_config.sh ]; then
    echo "Error: build_config.sh not found in current directory"
    exit 1
fi
source ./build_config.sh

# Define Windows-specific variables
CC="x86_64-w64-mingw32-gcc"
STRIP="x86_64-w64-mingw32-strip"
LIBS="-lm -lwinpthread -lws2_32"
OUTPUT="${OUT_DIR}/audiodsp_win64.dll"

# Linker flags
# --subsystem,windows changes the subsystem to GUI (default in MSVC)
# -static makes the DLL self-contained and for GUI
LDFLAGS="-Wl,--subsystem,windows,--warn-unresolved-symbols -static"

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
$CC $CFLAGS $DEFINES -I. $SOURCES $LIBS $LDFLAGS -o $OUTPUT

# Strip debug symbols for smaller binary (if not debugging)
$STRIP $OUTPUT

echo "Built: $OUTPUT"

