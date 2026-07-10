:: build_config.bat - Shared definitions for Windows builds

:: Set to 1 to compile for plugin
set PLUGIN_MODE=0

:: Source files to compile
set SOURCES="audiodsp.c external\kiss_fft.c external\kiss_fftr.c"

:: Preset can also be set, e.g: /DPV_PRESET_HIGH
set FLAGS=/Dkiss_fft_scalar=double ^
    /DPV_ENABLE_PHASE_LOCKING=1 ^
    /DPV_ENABLE_TRANSIENT_PRES=1 ^
    /DPV_ENABLE_IDENTITY_RESET=1 ^
    /DPV_ENABLE_PERIODIC_RESET=1 ^
    /DPV_ENABLE_ADAPTIVE_HOP=1 ^
    /DPV_ENABLE_GROUP_DELAY=0 ^
    /DPV_ENABLE_MULTIRES=0 ^
    /DPV_ENABLE_PSYCHOACOUSTIC=0 ^
    /DPV_ENABLE_THREAD_SAFE_RING=0

set PLUGIN_FLAGS=/Dkiss_fft_scalar=double ^
    /DPV_ENABLE_PHASE_LOCKING=1 ^
    /DPV_ENABLE_TRANSIENT_PRES=1 ^
    /DPV_ENABLE_IDENTITY_RESET=1 ^
    /DPV_ENABLE_PERIODIC_RESET=1 ^
    /DPV_ENABLE_ADAPTIVE_HOP=1 ^
    /DPV_ENABLE_GROUP_DELAY=0 ^
    /DPV_ENABLE_MULTIRES=0 ^
    /DPV_ENABLE_PSYCHOACOUSTIC=0 ^
    /DPV_ENABLE_THREAD_SAFE_RING=1

:: Output directory
set OUT_DIR=out
