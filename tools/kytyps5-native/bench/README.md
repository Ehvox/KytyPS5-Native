# Benchmark (Grand Theft Auto VI)

A reproducible benchmark for *Grand Theft Auto VI* (PPSA38500, **version 01.002.001**) in KytyPS5-Native: you record a
drive once, then the benchmark replays exactly that drive as often as you like and measures it. Compare settings,
Kyty versions or kernels on the same route.

## Use

In the game, open the Home menu (PS button, or F10) and choose **Benchmark**:

- **Record benchmark** `< 5 min >` (Left / Right: 1, 2, 3, 5 or 10 min). The game restarts in a save of the
  benchmark's own, a copy of your last save. Walk to where your route should start, press **R3 + D-pad down** and stand
  still: the cars around are pushed away and a car comes. Get in. Recording starts once you are seated (**REC**, top
  right) and stops after the chosen time (R3 + D-pad down ends it sooner). Thrown out of the car: the recording pauses
  (**PAUSED**) until you are back in. Then the game restarts as you left it.
- **Start benchmark**. The game restarts from the save the route was recorded from and drives the route by itself
  (**REPLAY**): the car is put back on the recorded path every frame, so traffic cannot push it off the route.
  Then the game restarts as you left it.
- **Results**. The finished runs, newest first (Left / Right: older / newer), each compared with the run before it on
  the same route: frame rate, 1% low, frame times, stutters, GPU time per frame, power, temperature, Kyty's CPU use,
  memory, disk reads, and the traffic around the route (vehicles within 60 m). Settings that differ between the two
  runs (Kyty version, graphics settings, `KYTY_*` variables) are listed. **Clear all results** (Cross twice) moves the
  runs to a bin folder; nothing is deleted and the route is kept.

Each player records their own route; none is shipped. The benchmark only reads your save (to copy it when recording)
and never writes it: it plays in its own data folder. The game itself still rewrites a few small files of your save
each time it starts normally, as it always does.

## Screenshots

From a short test of the mechanism on a BC-250 (a 1-minute route, two replays), not a real benchmark route.

| | |
|---|---|
| ![Home menu](screenshots/1-menu.jpg) Home menu (PS button or F10) | ![Benchmark page](screenshots/2-benchmark-page.jpg) The Benchmark page |
| ![Record length](screenshots/3-record-length.jpg) Record: Left / Right sets the length | ![Recording](screenshots/4-recording.jpg) Recording (**REC**, top right) |
| ![Replay](screenshots/5-replay.jpg) Replay (**REPLAY**): the same drive, by itself | |

![Results](screenshots/6-results-compared.jpg)

Results: a replay compared with the one before it (green better, red worse). Here the two runs differ by the Kyty
build, listed above the table; the traffic changed because the count was capped at 64 vehicles in the older run.

## Where things are

`~/.local/share/KytyPS5-Native-bench/` (`KYTY_BENCH_DIR` to move it):

| | |
|---|---|
| `route/` | the recorded route: `bench-record.bin`, the save it starts from (`ref-save/`), `bench-track.csv` |
| `runs/<date>-<mode>/` | one run: `report.txt`, `resume.json`, `flips.csv` (every frame), `system.csv`, `threads.csv`, `kyty.log`, `env.txt` |
| `results.tsv` | one line per run |
| `sandbox/` | the benchmark's data folder (its save, its logs) |
| `menu.log` | what was asked and what happened |
| `test.cfg` | optional, for testing the mechanism without a player: `test_input=1` and `autostart_s=5` make Vice Suite drive a made-up route and start the recording by itself |

From a terminal: `<Kyty>/bench/kyty-bench.sh status`, `results [n]`, `clear`.

## How it works

The Home menu runs `kyty-bench.sh menu record|replay`, which leaves a request, and Kyty exits as for **Restart game**.
`kytyps5-run.sh` starts again, finds the request and makes this start the benchmark's session: its own
`XDG_DATA_HOME`, the Vice Suite loader preloaded, Kyty's frame trace on, its real-time threads off (they made loading
stop the game). `kyty-bench.sh watch` measures next to the game and closes it when the route is done; `finish`
collects the files and writes the report; then the game starts again as it was (also after a crash in the benchmark,
without Kyty's end screen: the results page says how the run ended). No Steam, systemd or root needed.

The game is driven by **Vice Suite** (voidgrain), through ConnorHowell's KytyPS5 port, with a benchmark module added:
see [`vice-suite/README.md`](vice-suite/README.md). Vice Suite is CC BY-NC-SA 4.0 (non-commercial), unlike the rest of
this repository.

Needs `python3` (as `kytyps5-run.sh` does). Other games and other versions of GTA VI: no Benchmark page.
