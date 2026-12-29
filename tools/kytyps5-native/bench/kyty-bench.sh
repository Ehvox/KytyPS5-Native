#!/bin/bash
# Reproducible benchmark for Grand Theft Auto VI (PPSA38500 01.002.001) on KytyPS5-Native.
#
# The in-game Home menu (F10 / PS) has a Benchmark page when kytyps5-run.sh finds this script next to it:
#   Record benchmark   the game restarts in a save of the benchmark's own (a copy of your last save). Walk to where
#                      the route should start, press R3 + D-pad down and stay still: a car comes. Get in; the
#                      recording starts once you are seated and stops after the chosen time (R3 + D-pad down: sooner).
#   Start benchmark    the game restarts from the save the route was recorded from and drives the recorded path by
#                      itself (the car is put back on the path every frame), measuring frame times, CPU, GPU, memory
#                      and disk. At the end the game restarts as you left it.
#   Results            the finished runs, each compared with the run before it on the same route.
# Your own save is only read (when recording), never written. Each player records their own route.
#
# How it fits in: "menu" (called by the Home menu) leaves a request and Kyty exits with the restart status; the run
# script starts again, asks "session-env" for the benchmark session's environment (its own XDG_DATA_HOME, the Vice
# Suite loader), runs "watch" next to the game, and "finish" when it closes, then starts the game normally again.
# No Steam, systemd or root needed: it works wherever kytyps5-run.sh works.
#
# Commands: menu replay|record [seconds] | results [n] | clear | status   (and, for kytyps5-run.sh only:
# session-env <title> | watch <game> | finish <exit status>)
# Data: ${XDG_DATA_HOME:-~/.local/share}/KytyPS5-Native-bench (KYTY_BENCH_DIR): route/, runs/, results.tsv, bin/,
# sandbox/ (the benchmark's own save and logs), menu.log.
#
# The game is driven by Vice Suite (voidgrain, https://github.com/voidgrain/vice-suite, on XeMo's basic-menu-src),
# through ConnorHowell's KytyPS5 port (https://github.com/ConnorHowell/vice-suite-kyty), with a benchmark module
# added (vice-suite/). CC BY-NC-SA 4.0: see vice-suite/README.md.
set -u
TITLE=PPSA38500
HERE=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
VS=$HERE/vice-suite
APPDIR=$(dirname "$HERE")
REAL=${KYTY_BENCH_REAL_DATA:-${XDG_DATA_HOME:-$HOME/.local/share}}
CONFIG=${XDG_CONFIG_HOME:-$HOME/.config}/KytyPS5-Native
BH=${KYTY_BENCH_DIR:-$REAL/KytyPS5-Native-bench}
ROUTE=$BH/route
REQ=$BH/request
ACTIVE=$BH/active
SBX=$BH/sandbox
SHARE=$SBX/share/KytyPS5-Native
SAVES=$SHARE/data/_SaveData/$TITLE
VSDATA=$SHARE/ViceSuite
MENULOG=$BH/menu.log

say() { printf '%s %s\n' "$(date '+%F %T')" "$*"; }
log() { mkdir -p "$BH" && say "$*" >> "$MENULOG"; }
mono() { python3 -I -c 'import time; print("%.3f" % time.monotonic())'; }
game_pid() { for p in $(pgrep -x kyty_emulator); do tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null | grep -q -- '--game' && echo "$p"; done | head -1; }
kv() { sed -n "s/^$1=//p" "$2" 2>/dev/null | head -1; }  # key=value files (request, active)

# The sandbox: its own data and logs, links to everything else Kyty and its upscalers keep in the data folder.
tree() {
	mkdir -p "$SHARE/data/_SaveData" "$SHARE/logs" "$SBX/old-saves" "$VSDATA" || return 1
	local e n
	for n in HelixSR Steam vulkan fonts icons; do
		e=$REAL/$n
		[ -e "$e" ] || continue
		[ -e "$SBX/share/$n" ] || [ -L "$SBX/share/$n" ] || ln -s "$e" "$SBX/share/$n"
	done
	for e in "$REAL/KytyPS5-Native"/* "$REAL/KytyPS5-Native"/.mangoapp-was-on; do
		[ -e "$e" ] || continue
		n=${e##*/}
		case $n in data | logs | .running) continue ;; esac
		[ -e "$SHARE/$n" ] || [ -L "$SHARE/$n" ] || ln -s "$e" "$SHARE/$n"
	done
	for n in _Trophies _DownloadData; do
		[ -e "$SHARE/data/$n" ] || { [ -d "$REAL/KytyPS5-Native/data/$n" ] && cp -a "$REAL/KytyPS5-Native/data/$n" "$SHARE/data/$n"; }
	done
	return 0
}

# The sandbox's save becomes a copy of $1; the one before goes to old-saves (the last 5 are kept).
seed() {
	[ -d "$1" ] || return 1
	if [ -d "$SAVES" ]; then mv "$SAVES" "$SBX/old-saves/$(date +%Y%m%d-%H%M%S)" || return 1; fi
	cp -a "$1" "$SAVES" || return 1
	ls -1d "$SBX"/old-saves/*/ 2>/dev/null | head -n -5 | while read -r d; do rm -rf "$d"; done
}

# The disk a file is on (sdb for /run/media/.../game.zar), for the disk read rate.
disk_of() {
	local src pk
	src=$(df --output=source "$1" 2>/dev/null | tail -n 1)
	pk=$(lsblk -no PKNAME "$src" 2>/dev/null | head -n 1)
	pk=${pk:-${src##*/}}
	[ -e "/sys/block/$pk/stat" ] && echo "$pk"
}

case ${1:-status} in
menu)
	# Called by the Home menu while the game runs; what it prints is shown there (one or two short sentences).
	# Exit 0: Kyty restarts the game into the benchmark. Anything else: the message is shown and the game goes on.
	mode=${2:-replay}
	case $mode in replay | record) ;; *) echo "Unknown benchmark mode: $mode."; exit 2 ;; esac
	secs=300
	if [ "$mode" = record ] && [ -n "${3:-}" ]; then
		[[ $3 =~ ^[0-9]+$ ]] && [ "$3" -ge 30 ] && [ "$3" -le 900 ] || { echo "Recording length out of range: $3 s."; exit 2; }
		secs=$3
	fi
	[ -f "$VS/vice_suite.elf" ] && [ -f "$VS/libvs-kyty.so" ] || { echo "Benchmark files missing in $VS."; exit 1; }
	command -v python3 > /dev/null || { echo "The benchmark needs python3."; exit 1; }
	if [ "$mode" = replay ] && ! { [ -f "$ROUTE/bench-record.bin" ] && [ -d "$ROUTE/ref-save" ]; }; then
		echo "No route recorded yet: record one first (Record benchmark)."; exit 1
	fi
	if [ "$mode" = record ] && [ ! -d "$REAL/KytyPS5-Native/data/_SaveData/$TITLE" ]; then
		echo "No save of this game yet: play until it saves once, then record."; exit 1
	fi
	mkdir -p "$BH" || { echo "Cannot write to $BH."; exit 1; }
	printf 'mode=%s\nduration_s=%s\nattempt=1\n' "$mode" "$secs" > "$REQ" || { echo "Cannot write to $BH."; exit 1; }
	log "menu: $mode requested${3:+ ($secs s)}"
	echo "The game restarts into the benchmark ($mode, in its own save), then starts again as you left it."
	;;
session-env)
	# kytyps5-run.sh, at each start of this title, before it sets its folders: with a request and on a restart, set
	# up the sandbox and print the benchmark session's environment (shell code it evals). Else nothing.
	[ "${2:-}" = "$TITLE" ] && [ -f "$REQ" ] || exit 0
	if [ -z "${KYTYPS5_RESTARTS:-}" ]; then
		rm -f "$REQ"; log "request dropped: the game was started anew, not restarted from the menu"; exit 0
	fi
	mode=$(kv mode "$REQ") secs=$(kv duration_s "$REQ") attempt=$(kv attempt "$REQ")
	rm -f "$REQ"
	stamp=$(date +%Y%m%d-%H%M%S)
	RUN=$BH/runs/$stamp-$mode
	fail() { log "benchmark $mode not started: $*"; exit 0; }
	mkdir -p "$RUN" || fail "cannot create $RUN"
	tree || fail "cannot create the sandbox in $SBX"
	if [ "$mode" = record ]; then
		seed "$REAL/KytyPS5-Native/data/_SaveData/$TITLE" || fail "cannot copy your save"
		mkdir -p "$RUN/ref-save" && cp -a "$SAVES/." "$RUN/ref-save/" || fail "cannot keep the starting save"
		route=$stamp
	else
		seed "$ROUTE/ref-save" || fail "cannot copy the route's starting save"
		cp "$ROUTE/bench-record.bin" "$VSDATA/bench-record.bin" || fail "no recorded route"
		route=$(cat "$ROUTE/recorded" 2>/dev/null)
	fi
	for f in bench-done bench-state bench-track.csv; do [ -f "$VSDATA/$f" ] && mv -f "$VSDATA/$f" "$VSDATA/$f.prev"; done
	[ "$mode" = record ] && [ -f "$VSDATA/bench-record.bin" ] && mv -f "$VSDATA/bench-record.bin" "$VSDATA/bench-record.bin.prev"
	{
		echo "mode=$mode"
		echo "model=${KYTY_BENCH_MODEL:-italirsx}"
		echo "hour=${KYTY_BENCH_HOUR:-12}"
		echo "duration_s=${secs:-300}"   # a replay takes the recorded length
		echo "checkpoint_s=30"
		echo "resync_m=6"
		echo "settle_s=12"
		echo "start_delay_s=5"
		echo "shockwaves=2"
		echo "guide=1"                  # replay: the car is put back on the recorded path every frame
		echo "knock_m=1.5"              # a push of more than 1.5 m in one frame counts as a collision
		# Testing the mechanism without a player: $BH/test.cfg (e.g. test_input=1 and autostart_s=5: Vice Suite drives
		# a made-up route and starts the recording by itself). Its lines win, being read last.
		[ -f "$BH/test.cfg" ] && grep -E '^[a-z_]+=[0-9.]+$' "$BH/test.cfg"
	} > "$VSDATA/bench.cfg"
	cp "$VSDATA/bench.cfg" "$RUN/"
	log_size=$(stat -c %s "$SHARE/logs/$TITLE.log" 2>/dev/null || echo 0)
	printf 'mode=%s\nrun=%s\nroute=%s\nattempt=%s\nduration_s=%s\nlog_size=%s\n' "$mode" "$RUN" "$route" "${attempt:-1}" \
		"${secs:-300}" "$log_size" > "$ACTIVE"
	log "benchmark $mode: session starting ($RUN)"
	q() { printf 'export %s=%q\n' "$1" "$2"; }
	q XDG_DATA_HOME "$SBX/share"
	q KYTY_BENCH_REAL_DATA "$REAL"
	q KYTY_BENCH_SESSION 1                       # no Benchmark row in the benchmark's own session
	# Real-time threads off: with them the game took 25-31 s to load without a frame and stopped itself past ~30 s.
	# The env file is read after this and wins if it names the variable.
	q KYTY_THREAD_RT 0
	q KYTY_NATIVE_GPU_FLIP_TRACE 1               # frame times: flips.csv needs both
	q KYTY_NATIVE_GPU_FLIP_STATS 1
	q KYTY_BENCH_INDICATOR "$VSDATA/bench-state" # REC / REPLAY / READY / PAUSED, top right
	q KYTY_BENCH_INDICATOR_MODE "$mode"
	q LD_PRELOAD "$VS/libvs-kyty.so${LD_PRELOAD:+:$LD_PRELOAD}"
	q VICE_SUITE_ELF "$VS/vice_suite.elf"
	q VICE_SUITE_DATA "$VSDATA"
	;;
watch)
	# kytyps5-run.sh, in the background while the benchmark session's game runs: measures, ends the run when the route
	# is done, and stops a game that hangs. Its findings go to <run>/watch for "finish".
	[ -f "$ACTIVE" ] || exit 0
	RUN=$(kv run "$ACTIVE") mode=$(kv mode "$ACTIVE") secs=$(kv duration_s "$ACTIVE")
	W=$RUN/watch
	: > "$W"
	disk=$(disk_of "${2:-/}")
	pid= t_start= run_s= watchers=
	trap 'for w in $watchers; do kill -TERM $w 2>/dev/null; done; exit 0' TERM INT HUP EXIT
	# Safety limits: before the route starts, 15 min for a replay (loading, setting up) and 60 min for a recording
	# (you walk to the start at your pace); once started, the route's length plus 5 min.
	# (a replay takes the recorded length, up to 15 min: 20 min then).
	pre_limit=900 run_limit=1200
	[ "$mode" = record ] && pre_limit=3600 run_limit=$(( ${secs:-300} + 300 ))
	while :; do
		if [ -z "$pid" ]; then
			pid=$(game_pid)
			if [ -n "$pid" ]; then
				t_start=$(date +%s)
				echo "pid=$pid" >> "$W"; echo "t_start=$t_start" >> "$W"
				tr '\0' '\n' < "/proc/$pid/environ" | grep -E '^(KYTY_|LD_PRELOAD|VICE_SUITE)' | sort > "$RUN/env.txt"
				nice -n 5 python3 -I "$HERE/watch-threads.py" "$RUN" "$pid" > /dev/null 2>&1 &
				watchers="$watchers $!"
				KYTY_BENCH_DISK=$disk nice -n 5 python3 -I "$HERE/watch-system.py" "$RUN" "$pid" > /dev/null 2>&1 &
				watchers="$watchers $!"
			fi
		elif ! kill -0 "$pid" 2>/dev/null; then
			break
		fi
		if [ -n "$pid" ] && [ -z "$run_s" ] && grep -qs '^run' "$VSDATA/bench-state"; then
			run_s=$(date +%s); echo "run_mono=$(mono)" >> "$W"
		fi
		if [ -n "$pid" ] && [ -f "$VSDATA/bench-done" ]; then
			echo "end_mono=$(mono)" >> "$W"; echo "result=$(cut -d' ' -f1 "$VSDATA/bench-done")" >> "$W"
			sleep 3
			kill -TERM "$pid" 2>/dev/null
			break
		fi
		if { [ -n "$run_s" ] && [ $(( $(date +%s) - run_s )) -gt $run_limit ]; } ||
			{ [ -z "$run_s" ] && [ -n "$t_start" ] && [ $(( $(date +%s) - t_start )) -gt $pre_limit ]; }; then
			echo "result=timeout" >> "$W"
			kill -TERM "$pid" 2>/dev/null
			break
		fi
		sleep 1
	done
	;;
finish)
	# kytyps5-run.sh, once the benchmark session's game has closed (before it moves flips.csv away). Exit 0.
	[ -f "$ACTIVE" ] || exit 0
	RUN=$(kv run "$ACTIVE") mode=$(kv mode "$ACTIVE") route=$(kv route "$ACTIVE") attempt=$(kv attempt "$ACTIVE")
	secs=$(kv duration_s "$ACTIVE") log_size=$(kv log_size "$ACTIVE")
	rm -f "$ACTIVE"
	W=$RUN/watch
	pid=$(kv pid "$W") run_mono=$(kv run_mono "$W") end_mono=$(kv end_mono "$W") t_start=$(kv t_start "$W")
	result=$(kv result "$W"); result=${result:-interrupted}; [ -z "$pid" ] && result=no-game
	[ -f "$SHARE/data/flips.csv" ] && mv -f "$SHARE/data/flips.csv" "$RUN/flips.csv"
	[ -f "$SHARE/logs/$TITLE.log" ] && tail -c +$(( ${log_size:-0} + 1 )) "$SHARE/logs/$TITLE.log" > "$RUN/kyty.log"
	for f in bench-done bench-state bench-track.csv vice_suite.log loader.log; do [ -f "$VSDATA/$f" ] && cp "$VSDATA/$f" "$RUN/"; done
	ksha=$(sha256sum "$APPDIR/kyty_emulator" 2>/dev/null | cut -c1-8)
	kver=$("$APPDIR/kyty_emulator" --version 2>/dev/null | sed -n 's/.*git = \([^,]*\).*/\1/p' | head -n 1)
	gfx=$(python3 -I -c 'import json,sys; v=json.load(open(sys.argv[1])).get("values",{}); print(" ".join(f"{k}={v[k]}" for k in sorted(v)))' \
		"$CONFIG/graphics/$TITLE.graphics.json" 2>/dev/null)
	{ echo "mode $mode"; echo "pid ${pid:-}"; echo "run_mono ${run_mono:-}"; echo "end_mono ${end_mono:-}"; echo "result $result"
	  echo "exit ${2:-}"; echo "attempt ${attempt:-1}"; echo "route ${route:-}"; echo "kyty ${ksha:-?} ${kver:-unknown}"
	  echo "gfx ${gfx:-}"; } > "$RUN/info"
	if [ "$mode" = record ] && [ "$result" = ok ] && [ -f "$VSDATA/bench-record.bin" ]; then
		stamp=${RUN##*/}; stamp=${stamp%-record}
		[ -d "$ROUTE" ] && mv "$ROUTE" "$BH/route-before-$stamp"
		mkdir -p "$ROUTE" && cp "$VSDATA/bench-record.bin" "$ROUTE/" && cp -a "$RUN/ref-save" "$ROUTE/ref-save"
		cp "$VSDATA/bench-track.csv" "$ROUTE/" 2>/dev/null
		echo "$stamp" > "$ROUTE/recorded"
		log "route recorded: $stamp"
	fi
	alive=$(( $(date +%s) - ${t_start:-$(date +%s)} ))
	# The game stopped by itself while loading (an exception before the route started): once more.
	if [ "$result" = interrupted ] && [ -z "$run_mono" ] && [ "${attempt:-1}" -lt 2 ] && [ "$alive" -lt 240 ] &&
		grep -qs "Unhandled host exception" "$RUN/kyty.log"; then
		printf 'mode=%s\nduration_s=%s\nattempt=%s\n' "$mode" "${secs:-300}" $(( ${attempt:-1} + 1 )) > "$REQ"
		log "benchmark $mode: the game stopped while loading ($alive s): trying once more"
	fi
	python3 -I "$HERE/bench-report.py" "$RUN" > "$RUN/report.txt" 2>&1
	log "benchmark $mode finished: $result. $(head -n 1 "$RUN/report.txt")"
	;;
results)
	python3 -I "$HERE/bench-results.py" "$BH" "${2:-0}"
	;;
clear)
	# Home menu, Results page: the runs and results.tsv go to bin/<date>; nothing is deleted, the route is kept.
	[ -f "$ACTIVE" ] && { echo "A benchmark is running: clear the results after it."; exit 1; }
	bin=$BH/bin/$(date +%Y%m%d-%H%M%S)
	n=0
	for d in "$BH"/runs/*/; do [ -d "$d" ] || continue; mkdir -p "$bin/runs" && mv "$d" "$bin/runs/" && n=$((n + 1)); done
	for f in "$BH"/results*.tsv; do [ -f "$f" ] && mkdir -p "$bin" && mv "$f" "$bin/"; done
	[ "$n" -eq 0 ] && { echo "No results to clear."; exit 0; }
	echo "$n run(s) moved to the bin ($bin). The recorded route is kept."
	log "results cleared: $n run(s) -> $bin"
	;;
status)
	[ -f "$REQ" ] && echo "requested: $(kv mode "$REQ")"
	[ -f "$ACTIVE" ] && echo "running: $(kv mode "$ACTIVE") ($(kv run "$ACTIVE"))"
	[ -f "$VSDATA/bench-state" ] && echo "step: $(cat "$VSDATA/bench-state")"
	[ -f "$ROUTE/recorded" ] && echo "route recorded $(cat "$ROUTE/recorded")" || echo "no route recorded"
	ls -1d "$BH"/runs/* 2>/dev/null | tail -n 3
	;;
*) echo "usage: $0 menu replay|record [seconds] | results [n] | clear | status"; exit 2 ;;
esac
