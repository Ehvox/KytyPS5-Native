#!/usr/bin/env python3
# Report of one benchmark run (kyty-bench.sh finish): frames, CPU, GPU, memory, disk, route, over the route's window
# only (from "run" to "bench-done"). Writes resume.json (the Home menu's Results page reads it) and adds a line to
# <benchmark folder>/results.tsv.
#   bench-report.py [--no-tsv] <run folder>
import csv, json, os, re, sys, time, collections

args = [a for a in sys.argv[1:] if a != '--no-tsv']
D = args[0]
info = {}
for l in open(os.path.join(D, 'info')):
    k, _, v = l.strip().partition(' ')
    info[k] = v
try:
    t0, t1 = float(info.get('run_mono') or 0), float(info.get('end_mono') or 0)
except ValueError:
    t0 = t1 = 0
done_path = os.path.join(D, 'bench-done')
done = open(done_path).read().strip() if os.path.exists(done_path) else 'absent'
mode, result = info.get('mode', '?'), info.get('result', '?')
if not t0 or not t1 or t1 <= t0:
    print(f"no route window (result {result}, bench-done: {done})")
    sys.exit(0)
dur = t1 - t0
m = dur / 60

iv, big, gpu_ms, tr_ms = [], [], [], []
gpu_busy_total = 0.0  # GPU time of every frame of the route (ms): busy = this time / the route's length
fp = os.path.join(D, 'flips.csv')
if os.path.exists(fp):
    for r in csv.DictReader(open(fp)):
        try:
            t, v = float(r['t_s']), float(r['interval_ms'])
        except (ValueError, KeyError, TypeError):
            continue
        if t0 <= t <= t1:
            iv.append(v)
            try:
                gpu_busy_total += float(r.get('gpu_busy_ms') or 0)
            except ValueError:
                pass
            try:
                if float(r.get('dcbs') or 0) > 0:  # the game's frames (frame generation adds some with no work)
                    gpu_ms.append(float(r['gpu_busy_ms'])); tr_ms.append(float(r['translate_ms']))
            except (ValueError, KeyError, TypeError):
                pass
            if v > 90:
                big.append((t - t0, v, float(r.get('game_gap_ms') or 0), float(r.get('translate_ms') or 0)))


def col(rows, k):
    out = []
    for r in rows:
        try:
            out.append(float(r[k]))
        except (ValueError, KeyError, TypeError):
            pass
    return out


def med(v): return sorted(v)[len(v) // 2] if v else None
def avg(v): return sum(v) / len(v) if v else None


# the machine: system.csv (watch-system.py), over the route's window
hw = {}
hp = os.path.join(D, 'system.csv')
if os.path.exists(hp):
    rows = [r for r in csv.DictReader(open(hp)) if r.get('t_mono') and t0 <= float(r['t_mono']) <= t1]
    # GPU busy is not the driver's counter (it counts a busy queue, not work: 100 % all along) but the GPU time Kyty
    # measures for each frame, below.
    hw = {
        'gpu_mhz': med(col(rows, 'gpu_mhz')),
        'gpu_w': avg(col(rows, 'gpu_w')), 'gpu_w_max': max(col(rows, 'gpu_w'), default=None),
        'gpu_c_max': max(col(rows, 'gpu_c'), default=None),
        'cpu_pct': avg(col(rows, 'cpu_pct')), 'cpu_mhz': med(col(rows, 'cpu_mhz')),
        'ram_avail_min_mb': min(col(rows, 'avail_mb'), default=None), 'gtt_max_mb': max(col(rows, 'gtt_mb'), default=None),
        'disk_mb_s': avg(col(rows, 'disk_mb_s')), 'disk_mb_s_max': max(col(rows, 'disk_mb_s'), default=None),
        'major_faults_s': avg(col(rows, 'kyty_majflt_s')), 'major_faults_s_max': max(col(rows, 'kyty_majflt_s'), default=None),
    }
threads = wait = None
tp = os.path.join(D, 'threads.csv')
if os.path.exists(tp):
    c = q = 0.0
    for r in csv.DictReader(open(tp)):
        t = float(r['t_mono'])
        if t0 <= t <= t1:
            c += float(r['cpu_ms']); q += float(r['runq_ms'])
    if c:
        threads, wait = c / dur / 1000, 100 * q / c
bink = 0
kp = os.path.join(D, 'kyty.log')
if os.path.exists(kp):
    for l in open(kp, errors='replace'):
        if 'long wait' in l and 'Bink IO' in l:
            mm = re.search(r'(\d+\.\d+)-(\d+\.\d+)', l)
            if mm and t0 <= float(mm[2]) <= t1 and float(mm[2]) - float(mm[1]) > 0.06:
                bink += 1
field = lambda name: re.search(name + r'=([\d.]+)', done)
resync, mism, guided, knocks = field('resyncs'), field('mismatches'), field('guided'), field('knocks')
maxdev, reboards, paused = field('maxdev_m'), field('reboards'), field('paused_ms')
traffic, traffic_max = field('traffic_avg'), field('traffic_max')

row = collections.OrderedDict()
row['run'] = os.path.basename(D.rstrip('/'))
row['mode'] = mode
row['result'] = result
row['minutes'] = f"{m:.1f}"
for k in ('fps', 'gt37_min', 'gt50_min', 'gt90', 'game_stalls', 'gt90_min', 'game_stalls_min', 'p99_ms', 'p999_ms', 'low1'):
    row[k] = ''
if iv:
    s = sorted(iv); n = len(s); tail = s[int(n * .99):]
    stalls = sum(1 for b in big if b[2] > 0.5 * b[1])  # most of the frame spent waiting for the game itself
    row['fps'] = f"{1000 * n / sum(iv):.1f}"
    row['gt37_min'] = f"{sum(v > 37 for v in iv) / m:.0f}"
    row['gt50_min'] = f"{sum(v > 50 for v in iv) / m:.1f}"
    row['gt90'] = str(len(big))
    row['game_stalls'] = str(stalls)
    row['gt90_min'] = f"{len(big) / m:.1f}"
    row['game_stalls_min'] = f"{stalls / m:.1f}"
    row['p99_ms'] = f"{s[int(n * .99)]:.1f}"
    row['p999_ms'] = f"{s[int(n * .999)]:.1f}"
    row['low1'] = f"{1000 / (sum(tail) / len(tail)):.1f}"
row['kyty_threads'] = f"{threads:.2f}" if threads is not None else ''
row['cpu_wait_pct'] = f"{wait:.1f}" if wait is not None else ''
row['cpu_threads'] = str(os.cpu_count() or '')
row['bink_io_gt60ms'] = str(bink)
row['resyncs'] = resync[1] if resync else ''
row['car_foot_mismatches'] = mism[1] if mism else ''
row['guided'] = guided[1] if guided else '0'          # 1: the car follows the recorded path
row['knocks'] = knocks[1] if knocks else ''           # guided: pushes of more than 1.5 m in one frame
row['max_push_m'] = maxdev[1] if maxdev else ''
row['reboards'] = reboards[1] if reboards else ''     # guided: thrown out, then put back in the car
row['paused_s'] = f"{int(paused[1]) / 1000:.1f}" if paused else ''
row['traffic_avg'] = f"{float(traffic[1]):.1f}" if traffic else ''       # other vehicles within 60 m, counted once a second
row['traffic_max'] = traffic_max[1] if traffic_max else ''
row['gpu_busy_pct'] = f"{min(100.0, 100 * gpu_busy_total / 1000 / dur):.1f}" if gpu_busy_total else ''
row['gpu_ms_frame'] = f"{med(gpu_ms):.1f}" if gpu_ms else ''
row['translate_ms_frame'] = f"{med(tr_ms):.1f}" if tr_ms else ''
for k, v in hw.items():
    whole = k.endswith(('_mhz', '_mb', '_w', '_w_max', '_c_max'))
    row[k] = '' if v is None else (f"{v:.0f}" if whole or abs(v) >= 100 else f"{v:.1f}")
row['route'] = info.get('route', '')     # when the replayed route was recorded: only runs of the same route compare
row['kyty'] = info.get('kyty', '')       # sha256 (8) and version of kyty_emulator
row['gfx'] = info.get('gfx', '')         # the game's graphics settings (graphics/PPSA38500.graphics.json)

if iv:
    print(f"{row['fps']} fps, > 50 ms {row['gt50_min']}/min, > 37 ms {row['gt37_min']}/min, p99 {row['p99_ms']} ms, 1% low {row['low1']}")
else:
    print("no frames measured (no flips.csv)")
print(f"CPU: Kyty {row['kyty_threads']} threads busy of {row['cpu_threads']}, waiting for a CPU {row['cpu_wait_pct']} %; "
      f"Bink IO > 60 ms: {bink}" + (f"; GPU {row.get('gpu_busy_pct')} % {row.get('gpu_mhz')} MHz {row.get('gpu_w')} W" if hw else ''))
if row['guided'] == '1':
    print(f"route {row['minutes']} min, guided: {row['knocks']} collisions (largest push {row['max_push_m']} m), "
          f"put back in the car {row['reboards']} times (paused {row['paused_s']} s) ({result})")
else:
    print(f"route {row['minutes']} min, resyncs {row['resyncs']}, car / on-foot mismatches {row['car_foot_mismatches']} ({result})")
print()
for k, v in row.items():
    print(f"{k}\t{v}")
if big:
    print("\nframes > 90 ms (s from the start, ms, game_gap, translation):")
    for b in big:
        print(f"  {b[0]:7.1f} s  {b[1]:5.0f}  {b[2]:5.0f}  {b[3]:5.1f}")

with open(os.path.join(D, 'resume.json'), 'w') as f:
    json.dump(row, f, ensure_ascii=False, indent=1)

if '--no-tsv' in sys.argv:
    sys.exit(0)
tsv = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(D))), 'results.tsv')
if os.path.exists(tsv) and open(tsv).readline().rstrip('\n').split('\t') != list(row.keys()):
    os.replace(tsv, tsv[:-4] + time.strftime('-before-%Y%m%d-%H%M%S.tsv'))  # other columns: a new file
new = not os.path.exists(tsv)
with open(tsv, 'a') as f:
    if new:
        f.write('\t'.join(row.keys()) + '\n')
    f.write('\t'.join(row.values()) + '\n')
