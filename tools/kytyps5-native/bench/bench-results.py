#!/usr/bin/env python3
# The Home menu's Results page: one finished benchmark run (replay), compared with the one before it on the same route.
#   bench-results.py <benchmark folder> [n]     n = 0 the newest, 1 the one before...
# Read by Kyty (gameMenu.cpp), one line per item:
#   !n total      position          @text   title          =text   a short line under the title (not wrapped)
#   # text        section           |       next column
#   label<TAB>value<TAB>difference<TAB>g|b|     g = better, b = worse, empty = neutral
# Exit 1 with a message when there is nothing to show.
import glob, json, os, sys

OUT = sys.argv[1]
want = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].lstrip('-').isdigit() else 0

# (label, key, unit shown, unit of the difference, sense: +1 higher is better, -1 lower is better, 0 neutral,
#  only: 'guided' / 'pad' / None)
PAGE = [
    ('# Frames', None, None, None, 0, None),
    ('Average FPS', 'fps', 'fps', 'fps', +1, None),
    ('1% low', 'low1', 'fps', 'fps', +1, None),
    ('Frame time, 99th pct', 'p99_ms', 'ms', 'ms', -1, None),
    ('Frame time, 99.9th pct', 'p999_ms', 'ms', 'ms', -1, None),
    ('Late frames (> 37 ms)', 'gt37_min', '/min', '/min', -1, None),
    ('Stutters (> 50 ms)', 'gt50_min', '/min', '/min', -1, None),
    ('Hitches (> 90 ms)', 'gt90_min', '/min', '/min', -1, None),
    ('  caused by the game itself', 'game_stalls_min', '/min', '/min', -1, None),
    ('# GPU', None, None, None, 0, None),
    ('Busy (Kyty GPU time)', 'gpu_busy_pct', '%', '%', 0, None),
    ('Clock', 'gpu_mhz', 'MHz', 'MHz', 0, None),
    ('GPU time per frame', 'gpu_ms_frame', '/ 33.3 ms', 'ms', -1, None),
    ('# Power and heat', None, None, None, 0, None),
    ('Power (GPU sensor)', 'gpu_w', 'W', 'W', 0, None),
    ('  peak', 'gpu_w_max', 'W', 'W', 0, None),
    ('Temperature, max', 'gpu_c_max', '°C', '°C', -1, None),
    ('|', None, None, None, 0, None),
    ('# CPU', None, None, None, 0, None),
    ('Kyty CPU use', 'kyty_threads', 'threads', 'thr', 0, None),
    ('Waiting for a free CPU thread', 'cpu_wait_pct', '%', '%', -1, None),
    ('Kyty GPU command translation', 'translate_ms_frame', 'ms/frame', 'ms', -1, None),
    ('Whole system load', 'cpu_pct', '%', '%', 0, None),
    ('Clock', 'cpu_mhz', 'MHz', 'MHz', 0, None),
    ('# Memory and disk', None, None, None, 0, None),
    ('RAM available, min', 'ram_avail_min_mb', 'MB', 'MB', +1, None),
    ('Memory re-read from disk', 'major_faults_s', '/s', '/s', -1, None),
    ('  peak', 'major_faults_s_max', '/s', '/s', -1, None),
    ('GPU memory (GTT), max', 'gtt_max_mb', 'MB', 'MB', 0, None),
    ('Game disk reads', 'disk_mb_s', 'MB/s', 'MB/s', 0, None),
    ('  peak', 'disk_mb_s_max', 'MB/s', 'MB/s', 0, None),
    ('Slow Bink video reads (> 60 ms)', 'bink_io_gt60ms', '', '', -1, None),
    ('# Route', None, None, None, 0, None),
    ('Length', 'minutes', 'min', 'min', 0, None),
    ('Collisions (car pushed)', 'knocks', '', '', -1, 'guided'),
    ('  largest push', 'max_push_m', 'm', 'm', -1, 'guided'),
    ('Put back in the car', 'reboards', '', '', -1, 'guided'),
    ('  time paused', 'paused_s', 's', 's', -1, 'guided'),
    ('Vehicles within 60 m, average', 'traffic_avg', 'cars', 'cars', 0, None),
    ('  peak', 'traffic_max', 'cars', 'cars', 0, None),
    ('Resyncs', 'resyncs', '', '', -1, None),
    ('Car / on-foot mismatches', 'car_foot_mismatches', '', '', -1, 'pad'),
]
# variables with no effect on the measurement (benchmark, menu, traces): left out of "Settings differ"
NOISE = ('KYTY_BENCH_', 'KYTY_MENU_BENCHMARK', 'KYTY_NATIVE_GPU_FLIP_TRACE', 'KYTY_NATIVE_GPU_FLIP_STATS')


def when(stamp):  # 20261213-182602 -> 2026-12-13 18:26
    s = stamp.split('-')
    if len(s) < 2 or len(s[0]) != 8 or len(s[1]) < 4:
        return stamp
    return f"{s[0][:4]}-{s[0][4:6]}-{s[0][6:]} {s[1][:2]}:{s[1][2:4]}"


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def decimals(v):
    return len(v.split('.')[1]) if '.' in v else 0


def derived(r):  # > 90 ms as a count -> /min
    m = num(r.get('minutes'))
    for k, total in (('gt90_min', 'gt90'), ('game_stalls_min', 'game_stalls')):
        if not r.get(k) and num(r.get(total)) is not None and m:
            r[k] = f"{num(r[total]) / m:.1f}"
    if not r.get('guided'):
        r['guided'] = '0'
    return r


def kyty_env(passage):
    env = {}
    try:
        for l in open(os.path.join(OUT, 'runs', passage, 'env.txt')):
            k, _, v = l.strip().partition('=')
            if k.startswith('KYTY') and not k.startswith(NOISE):
                env[k] = v
    except OSError:
        return None
    return env


def notes(prefix, items, width=118):  # short "=" lines (Kyty does not wrap them)
    out, line = [], prefix
    for it in items:
        add = it if line == prefix else '; ' + it
        if len(line) + len(add) > width and line != prefix:
            out.append(line + ';')
            line = '  ' + it
        else:
            line += add
    out.append(line + '.')
    return out


runs = []
for path in sorted(glob.glob(os.path.join(OUT, 'runs', '*-replay', 'resume.json')), reverse=True):
    try:
        r = json.load(open(path))
    except (OSError, ValueError):
        continue
    if r.get('result') == 'ok':
        runs.append(derived(r))
if not runs:
    print("No finished benchmark run yet: start one with Start benchmark.")
    sys.exit(1)
i = max(0, min(want, len(runs) - 1))
cur = runs[i]
stamp = cur['run'].rsplit('-', 1)[0]
route = cur.get('route', '')
prev = next((r for r in runs[i + 1:] if r.get('route', '') == route), None)
guided = cur.get('guided') == '1'

print(f"!{i} {len(runs)}")
print(f"@{when(stamp)}")
WHY = {'interrupted': 'the game stopped or was closed', 'no-game': 'the game did not start', 'timeout': 'it took too long',
       'failed': 'the route could not be set up'}
if i == 0:  # the last run started is not this one: say so, or this would read as its result
    last = sorted(glob.glob(os.path.join(OUT, 'runs', '*-replay')))[-1:]
    if last and os.path.basename(last[0]) > cur['run']:
        at = when(os.path.basename(last[0]).rsplit('-', 1)[0])
        try:
            res = dict(l.strip().partition(' ')[::2] for l in open(os.path.join(last[0], 'info'))).get('result', '?')
        except OSError:
            res = None  # no info file yet: running, or stopped dead
        active = os.path.exists(os.path.join(OUT, 'active'))
        if res is None and active:
            print(f"=A run started at {at} is in progress.")
        elif res != 'ok':
            print(f"=The run of {at} did not finish: {WHY.get(res, 'stopped')}.")
print((f"=Route recorded {when(route)}, " + ("guided replay (the car follows the recorded path)." if guided else
       "pad replay only (older route: record it again for a guided replay).")) if route else "=Route: unknown.")
kname = lambda r: (r.get('kyty') or '').split(' ')[-1] or 'unknown'
print(f"=Kyty: {kname(cur)}.  Graphics: {cur.get('gfx') or 'unknown'}." )
if prev:
    print(f"=Compared with the run of {when(prev['run'].rsplit('-', 1)[0])}.")
    diff = []
    if kname(cur) != kname(prev):
        diff.append(f"Kyty {kname(cur)} (was {kname(prev)})")
    if (cur.get('gfx') or '') != (prev.get('gfx') or ''):
        diff.append(f"graphics {cur.get('gfx') or 'unknown'} (was {prev.get('gfx') or 'unknown'})")
    a, b = kyty_env(cur['run']), kyty_env(prev['run'])
    if a is not None and b is not None:
        for k in sorted(set(a) | set(b)):
            if a.get(k) != b.get(k):
                diff.append(f"{k}={a.get(k, 'unset')} (was {b.get(k, 'unset')})")
    elif a is None or b is None:
        diff.append("Kyty variables not recorded for one of the runs")
    for line in (notes("=Settings differ from the compared run: ", diff) if diff else ["=Same settings as the compared run."])[:4]:
        print(line)
else:
    print("=First run on this route: nothing to compare with.")

for label, key, unit, dunit, sense, only in PAGE:
    if only and only != ('guided' if guided else 'pad'):
        continue
    if key is None:
        print(label)
        continue
    v = cur.get(key, '')
    if key == 'kyty_threads' and cur.get('cpu_threads'):
        unit = f"/ {cur['cpu_threads']} threads"
    if v == '':
        print(f"{label}\tn/a\t\t")
        continue
    shown = f"{v}%" if unit == '%' else f"{v} {unit}".strip()
    delta, flag = '', ''
    a, b = num(v), num(prev.get(key)) if prev else None
    if a is not None and b is not None:
        d = a - b
        if abs(d) < 10 ** -decimals(v) / 2:
            delta = '='
        elif abs(b) >= 1000 and unit != '%':
            delta = f"{100 * d / b:+.0f} %"           # large values: a relative difference
        else:
            delta = f"{d:+.{decimals(v)}f} {dunit}".strip()
        if sense and delta != '=' and (b == 0 or abs(d) / abs(b) > 0.02):
            flag = 'g' if d * sense > 0 else 'b'
    print(f"{label}\t{shown}\t{delta}\t{flag}")
