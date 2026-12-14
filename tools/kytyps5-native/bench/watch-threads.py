#!/usr/bin/env python3
# Benchmark: CPU and memory detail while the game runs (read-only, 10 Hz), on CLOCK_MONOTONIC (the clock of flips.csv,
# system.csv and Kyty's "long wait" lines).
#   watch-threads.py <run folder> <kyty pid> [hz=10]
#   threads.csv : per busy thread and tick: ms on a CPU, ms waiting for a free CPU (run queue, schedstat), state
#                 (R/S/D), major / minor page faults, CPU used
#   tids.csv    : tid -> name
#   mem.csv     : pressure (PSI) CPU / memory / IO in us stalled per tick, vmstat counters (reclaim, refaults,
#                 compaction, faults), meminfo, Kyty's RSS
#   cores.csv   : per CPU: % busy, % interrupts, % IO wait, MHz
import os, sys, time, signal
signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
out, pid = sys.argv[1], int(sys.argv[2])
hz = float(sys.argv[3]) if len(sys.argv) > 3 else 10.0
os.makedirs(out, exist_ok=True)
TK = os.sysconf('SC_CLK_TCK')
NCPU = os.cpu_count()

def rd(p):
    try:
        with open(p) as f: return f.read()
    except OSError: return None

VM = ['pgmajfault', 'pgfault', 'workingset_refault_file', 'workingset_refault_anon', 'workingset_activate_file',
      'pgsteal_kswapd', 'pgsteal_direct', 'pgscan_kswapd', 'pgscan_direct', 'allocstall_normal', 'allocstall_movable',
      'compact_stall', 'compact_fail', 'pswpin', 'pswpout', 'pgpgin', 'pgpgout', 'thp_fault_fallback', 'oom_kill']
MI = ['MemFree', 'MemAvailable', 'Cached', 'Active(file)', 'Inactive(file)', 'AnonPages', 'Shmem', 'Dirty',
      'Writeback', 'SwapFree', 'Mapped', 'Unevictable']
PS = [(r, k) for r in ('cpu', 'memory', 'io') for k in ('some', 'full')]

def vmstat():
    d = {}
    for l in (rd('/proc/vmstat') or '').splitlines():
        k, v = l.split(); d[k] = int(v)
    return [d.get(k, 0) for k in VM]

def meminfo():
    d = {}
    for l in (rd('/proc/meminfo') or '').splitlines():
        k, v = l.split(':'); d[k] = int(v.split()[0])
    return [d.get(k, 0) // 1024 for k in MI]

def psi():
    v = []
    for r, k in PS:
        s = rd(f'/proc/pressure/{r}') or ''
        line = next((l for l in s.splitlines() if l.startswith(k)), 'total=0')
        v.append(int(line.rsplit('total=', 1)[1]))
    return v

def cpus():
    v = {}
    for l in (rd('/proc/stat') or '').splitlines():
        if l.startswith('cpu') and l[3].isdigit():
            p = l.split(); n = list(map(int, p[1:9]))  # user nice system idle iowait irq softirq steal
            v[int(p[0][3:])] = n
    return v

def mhz(c):
    s = rd(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq')
    return int(s) // 1000 if s else ''

def thread(tid):
    s = rd(f'/proc/{pid}/task/{tid}/stat'); q = rd(f'/proc/{pid}/task/{tid}/schedstat')
    if s is None or q is None: return None
    f = s[s.rindex(')') + 2:].split()  # f[0] = state (field 3)
    run, wait, _ = map(int, q.split())
    return f[0], int(f[7]), int(f[9]), int(f[36]), run, wait  # state, minflt, majflt, cpu, ns on CPU, ns waiting

ft = open(os.path.join(out, 'threads.csv'), 'w', buffering=1 << 16)
ft.write('t_mono,tid,cpu_ms,runq_ms,state,majflt,minflt,core\n')
fn = open(os.path.join(out, 'tids.csv'), 'w', buffering=1)
fn.write('t_mono,tid,name\n')
fm = open(os.path.join(out, 'mem.csv'), 'w', buffering=1 << 16)
fm.write('t_mono,' + ','.join(f'psi_{r}_{k}_us' for r, k in PS) + ',' + ','.join(VM) + ',' +
         ','.join(k.replace('(', '_').replace(')', '') + '_mb' for k in MI) + ',kyty_rss_mb\n')
fc = open(os.path.join(out, 'cores.csv'), 'w', buffering=1 << 16)
fc.write('t_mono,' + ','.join(f'c{c}_busy,c{c}_irq,c{c}_iow,c{c}_mhz' for c in range(NCPU)) + '\n')

names, prev_t = {}, {}
pv, pp, pc = vmstat(), psi(), cpus()
period, n = 1.0 / hz, 0
nxt = time.monotonic()
try:
 while os.path.exists(f'/proc/{pid}'):
     nxt += period
     time.sleep(max(0.0, nxt - time.monotonic()))
     t = time.monotonic(); n += 1
     try: tids = os.listdir(f'/proc/{pid}/task')
     except OSError: break
     rows = []
     for tid in tids:
         x = thread(tid)
         if x is None: continue
         if tid not in names or n % int(hz * 10) == 0:
             nm = (rd(f'/proc/{pid}/task/{tid}/comm') or '').strip()
             if names.get(tid) != nm:
                 names[tid] = nm; fn.write(f'{t:.3f},{tid},{nm}\n')
         p = prev_t.get(tid); prev_t[tid] = x
         if p is None: continue
         cpu, rq = (x[4] - p[4]) / 1e6, (x[5] - p[5]) / 1e6
         mj, mn = x[2] - p[2], x[1] - p[1]
         if cpu > 0.5 or rq > 0.5 or mj or x[0] == 'D':
             rows.append(f'{t:.3f},{tid},{cpu:.1f},{rq:.1f},{x[0]},{mj},{mn},{x[3]}\n')
     ft.write(''.join(rows))
     v, s, c = vmstat(), psi(), cpus()
     rss = rd(f'/proc/{pid}/statm')
     rss = int(rss.split()[1]) * 4096 // (1 << 20) if rss else ''
     fm.write(f'{t:.3f},' + ','.join(str(a - b) for a, b in zip(s, pp)) + ',' +
              ','.join(str(a - b) for a, b in zip(v, pv)) + ',' + ','.join(map(str, meminfo())) + f',{rss}\n')
     cols = []
     for k in range(NCPU):
         a, b = c.get(k), pc.get(k)
         if not a or not b: cols += ['', '', '', '']; continue
         d = [x - y for x, y in zip(a, b)]; tot = sum(d) or 1
         cols += [f'{100 * (tot - d[3] - d[4]) / tot:.0f}', f'{100 * (d[5] + d[6]) / tot:.0f}', f'{100 * d[4] / tot:.0f}',
                  str(mhz(k)) if n % int(hz) == 0 else '']
     fc.write(f'{t:.3f},' + ','.join(cols) + '\n')
     pv, pp, pc = v, s, c
     if n % int(hz) == 0:
         for f in (ft, fm, fc): f.flush()
finally:
    for f in (ft, fn, fm, fc): f.close()
