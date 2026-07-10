#!/bin/bash

# 1. Linux x64 and ARM64
./0_compile-linux.sh
./0_compile-linux-arm.sh

# 2. Android cross-compilation (ARMV7 and ARMV8)
./0_compile-android-armv7.sh
./0_compile-android-armv8.sh

# 3. Windows cross-compilation (MinGW‑w64)
./0_compile-win.sh

