# Audio DSP library

The C library for the core audio DSP is only supported on these platforms: **Windows, Linux, macOS, Android**. For iOS and HTML5, only the pure-Python fallback works (not tested yet?), albeit slower.

## Feature flags

You can tweak the default build flags (features) in `build_config.bat` or `build_config.sh` for the phase vocoder. By default (1 is enabled, 0 is disabled):

```
PV_ENABLE_PHASE_LOCKING      peak-locking                    default 1
PV_ENABLE_TRANSIENT_PRES     transient detection             default 1
PV_ENABLE_IDENTITY_RESET     DC/Nyquist zero-phase           default 1
PV_ENABLE_PERIODIC_RESET     drift-safety periodic reset     default 1
PV_ENABLE_ADAPTIVE_HOP       shrink hop_out on transients    default 1
PV_ENABLE_GROUP_DELAY        group-delay propagation         default 0
PV_ENABLE_MULTIRES           dual-window analysis            default 0
PV_ENABLE_PSYCHOACOUSTIC     Bark-band masking               default 0
PV_ENABLE_THREAD_SAFE_RING   thread-safe SPSC ring buffers   default 0
```

(At a bare minimum, I'd recommend to enable phase locking and transient detection - the `FormantShift` effect requires it, so if you want to use that...)

## iOS
iOS would require a static-linked custom Ren'Py binary - which is much more complex to do (requires direct integration of the library into the Ren'Py engine binary, completely bypassing the `ctypes` wrapper, which means modifications with the Python build for iOS - i.e. the tedious procedure would need to be redone at each new Ren'Py version). If successful in this complex undertaking, you'd need to use my custom Ren'Py binary with each new version - and I'd have to maintain an unofficial iOS Ren'Py build. I might experiment with this someday (which involves editing the toolchain [Ren'Py GitHub repo](https://github.com/renpy/renpy-build/)), but not anytime soon (given I don't have an iPhone for real-time testing, although I can use iOS Simulator with Xcode).

## Web
For HTML5/Web, WebAssembly uses the browser sandbox, and thus `ctypes` cannot load native code. The solution here would be to use *Emscripten* and compile the C library code to a WebAssembly module - if at all possible with the numerous limitations. This would likely require very specific (reduced/heavily altered) code for a separate build - then using some JavaScript to load the `.wasm` module and expose its functions for Python via `renpy.emscripten`. This might be feasible for small(er) modifications, but in this case, it would require an entirely redesigned module just for the Web build - as much as all the limitations could allow. Due to the involved complexity (and the likely outcome of having to maintain two different editions of the same module), I'm not going to do this.
