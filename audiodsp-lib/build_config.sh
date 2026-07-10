# build_config.sh - Shared definitions for all Unix-like builds

# ----------------
# Common variables
# ----------------

# Source files
SOURCES="audiodsp.c external/kiss_fft.c external/kiss_fftr.c"

# Compiler flags
# -O2 is used here, alternatively -Os is better for size (if that's preferable)
CFLAGS="-O2 -shared -fPIC"

# Feature flags (phase vocoder + kiss_fft)
# Note: No safe ring enabled for the library export (change to 1 if building plugin)
DEFINES="-Dkiss_fft_scalar=double \
         -DPV_ENABLE_PHASE_LOCKING=1 \
         -DPV_ENABLE_TRANSIENT_PRES=1 \
         -DPV_ENABLE_IDENTITY_RESET=1 \
         -DPV_ENABLE_PERIODIC_RESET=1 \
         -DPV_ENABLE_ADAPTIVE_HOP=1 \
         -DPV_ENABLE_GROUP_DELAY=0 \
         -DPV_ENABLE_MULTIRES=0 \
         -DPV_ENABLE_PSYCHOACOUSTIC=0 \
         -DPV_ENABLE_THREAD_SAFE_RING=0"

# Output directory
OUT_DIR="out"

# -----------------------------------
# Android cross-compilation variables
# -----------------------------------

# Set this to your NDK path
# Source: https://developer.android.com/ndk/downloads/
NDK_PATH="/home/user/android-ndk-r27d"

# Set the target Android API level (e.g., 21 for Android 5.0+)
API_LEVEL=21

# The HOST_TAG is based on your current system's architecture (change if needed)
HOST_TAG="linux-x86_64"
