#!/usr/bin/env python3
# Benchmark: the machine at 10 Hz while the game runs (read-only); stops when the pid is gone.
#   watch-system.py <run folder> <kyty pid>        KYTY_BENCH_DISK: the game's disk (sdb), for its read rate
# system.csv: t_wall, t_mono (the clock of flips.csv), GPU (busy %, MHz, W, C, GTT / VRAM MB), CPU (total %, busiest
# CPU % and its number, mean MHz), Kyty (CPU % user / sys, major faults/s, threads waiting on the disk), RAM
# (available MB), the game's disk (MB/s read, requests in flight). Empty columns where the machine has no sensor.
import os, sys, time, glob

out, pid = sys.argv[1], int(sys.argv[2])
G = next((d for d in sorted(glob.glob('/sys/class/drm/card*/device')) if os.path.exists(d + '/gpu_busy_percent')), '/nonexistent')
H = (glob.glob(G + '/hwmon/hwmon*') or ['/nonexistent'])[0]
DISK = os.environ.get('KYTY_BENCH_DISK', '')
HZ = os.sysconf('SC_CLK_TCK')
NCPU = os.cpu_count()

def rd(p, d=''):
    try:
        with open(p) as f: return f.read()
    except OSError: return d

def cpu():
    r = {}
    for l in rd('/proc/stat').splitlines():
        if l.startswith('cpu'):
            f = l.split(); v = list(map(int, f[1:9]))
            r[f[0]] = (sum(v), v[3] + v[4])
    return r

def proc():
    s = rd(f'/proc/{pid}/stat')
    if not s: return None
    f = s[s.rfind(')') + 2:].split()
    return int(f[9]), int(f[11]), int(f[12])   # majflt, utime, stime

def dstat():
    f = rd(f'/sys/block/{DISK}/stat').split() if DISK else []
    return (int(f[2]), int(f[8])) if f else (0, 0)  # sectors read, in flight

def dwait():
    n = 0
    for t in glob.glob(f'/proc/{pid}/task/*/stat'):
        s = rd(t)
        if s and s[s.rfind(')') + 2] == 'D': n += 1
    return n

def sclk():
    for l in rd(G + '/pp_dpm_sclk').splitlines():
        if '*' in l: return l.split()[1].lower().replace('mhz', '')
    return ''

def mhz():
    v = [int(rd(p, '0')) for p in glob.glob('/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq')]
    return sum(v) // max(len(v), 1) // 1000

def avail():
    for l in rd('/proc/meminfo').splitlines():
        if l.startswith('MemAvailable'): return int(l.split()[1]) // 1024
    return 0

f = open(os.path.join(out, 'system.csv'), 'w', buffering=1)
f.write('t_wall,t_mono,gpu_busy,gpu_mhz,gpu_w,gpu_c,gtt_mb,vram_mb,cpu_pct,core_max_pct,core_max,cpu_mhz,'
        'kyty_usr_pct,kyty_sys_pct,kyty_majflt_s,kyty_dwait,avail_mb,disk_mb_s,disk_inflight\n')
c0, p0, d0, t0 = cpu(), proc(), dstat(), time.monotonic()
n = 0
while p0 is not None:
    time.sleep(0.1)
    c1, p1, d1, t1 = cpu(), proc(), dstat(), time.monotonic()
    if p1 is None: break
    dt = t1 - t0
    tot = c1['cpu'][0] - c0['cpu'][0]
    cpct = 100 * (1 - (c1['cpu'][1] - c0['cpu'][1]) / tot) if tot else 0
    best, bi = 0.0, -1
    for k in c1:
        if k == 'cpu': continue
        a = c1[k][0] - c0[k][0]
        u = 100 * (1 - (c1[k][1] - c0[k][1]) / a) if a else 0
        if u > best: best, bi = u, int(k[3:])
    slow = n % 10 == 0   # clocks, power, temperatures: 1 Hz
    f.write('%.3f,%.3f,%s,%s,%s,%s,%d,%d,%.0f,%.0f,%d,%s,%.0f,%.0f,%.0f,%s,%s,%.1f,%d\n' % (
        time.time(), t1, rd(G + '/gpu_busy_percent').strip(), sclk() if slow else '',
        (str(int(rd(H + '/power1_average', '0') or 0) // 1000000) if slow else ''),
        (str(int(rd(H + '/temp1_input', '0')) // 1000) if slow else ''),
        int(rd(G + '/mem_info_gtt_used', '0')) >> 20, int(rd(G + '/mem_info_vram_used', '0')) >> 20,
        cpct, best, bi, mhz() if slow else '',
        100 * (p1[1] - p0[1]) / HZ / dt, 100 * (p1[2] - p0[2]) / HZ / dt, (p1[0] - p0[0]) / dt,
        dwait() if slow else '', avail() if slow else '',
        (d1[0] - d0[0]) * 512 / 1e6 / dt, d1[1]))
    c0, p0, d0, t0 = c1, p1, d1, t1
    n += 1
