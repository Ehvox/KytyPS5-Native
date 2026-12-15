# Vice Suite, with a benchmark module

The benchmark drives *Grand Theft Auto VI* (PPSA38500, version 01.002.001 only) with **Vice Suite**:

- [Vice Suite](https://github.com/voidgrain/vice-suite) by voidgrain, built on
  [basic-menu-src](https://github.com/insertwhatever/basic-menu-src) by XeMo;
- its KytyPS5 port, [vice-suite-kyty](https://github.com/ConnorHowell/vice-suite-kyty) by ConnorHowell
  (version 1.4.1, commit `d90a5860c74675dc3e02e180980af64a82d094f0`).

**Licence: [CC BY-NC-SA 4.0](LICENSE)**, not the GPL of the rest of this repository: credit the authors above, no
commercial use, changes shared under the same licence. Offline story mode only.

## What is here

| File | What it is |
|---|---|
| `vice_suite.elf` | the menu, run inside the game, built from vice-suite-kyty `d90a586` with `vice-suite-bench.patch` (`make KYTY=1`) |
| `libvs-kyty.so` | its loader, preloaded into Kyty for the benchmark session only (`gcc -O2 -shared -fPIC kyty/vs-preload.c -lpthread -ldl`) |
| `vice-suite-bench.patch` | the changes, as `git format-patch` against `d90a586` |
| `LICENSE` | Vice Suite's licence |

sha256:

```
93ee2ee7867cf2edd2929220394e4757fea10ed9357959b8c017e57dee3296a2  vice_suite.elf
52344a3e2840f46c0f51ae78572e814dddeec075323f9cef67000908938003e7  libvs-kyty.so
```

## Changes (vice-suite-bench.patch)

- `src/game/Bench.cpp`, `Bench.h` (new) and three hooks (`main.cpp`, `core/Input.cpp`, `game/EngineCore.cpp`): the
  benchmark. Recording stores the pad and the car's path (a pose every 25 ms); the replay drives the same path, the car
  put back on it every frame, and counts collisions. Thrown out of the car: the recording pauses until you are seated
  again; the replay puts you back. The other vehicles within 60 m (moving or parked) are counted once a second (`cars_60m` in the track,
  `traffic_avg` / `traffic_max` at the end), so runs with more or less traffic can be told apart. Its files are in the session's `ViceSuite` folder (`bench.cfg`, `bench-state`,
  `bench-record.bin`, `bench-track.csv`, `bench-done`).
- `kyty/vs-preload.c`: reads of the game's memory that fail instead of crashing (a read in a range Kyty had reserved
  without read access killed the emulator about one start in eight).

## Build it yourself

```sh
git clone https://github.com/ConnorHowell/vice-suite-kyty && cd vice-suite-kyty
git checkout d90a5860c74675dc3e02e180980af64a82d094f0
git am /path/to/vice-suite-bench.patch
make KYTY=1 build/version_gen.h build/vice_suite.elf     # needs clang and lld
gcc -O2 -Wall -shared -fPIC -o libvs-kyty.so kyty/vs-preload.c -lpthread -ldl
```

Then put `build/vice_suite.elf` and `libvs-kyty.so` in this folder (next to `kyty-bench.sh`'s `vice-suite/` in an
installed Kyty).
