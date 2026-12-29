// The Home menu's Benchmark page and its results: which rows there are, what they run (a script in the benchmark program's
// place), what the pages say of its answers, and the way back. The real gameMenu.cpp; what the test does not reach is left
// without a definition (nativeGpu.cmake), as in MenuHeadsetTests.cpp.
#include "graphics/presentation/gameMenu.cpp"

#include <fstream>
#include <unistd.h>

#define CHECK(x)                                                                                                       \
	do {                                                                                                               \
		if (!(x)) {                                                                                                    \
			std::printf("BenchmarkMenuTests.cpp:%d: failed: %s\n", __LINE__, #x);                                      \
			std::fflush(stdout);                                                                                       \
			_exit(1);                                                                                                  \
		}                                                                                                              \
	} while (false)

namespace Libs::Controller {
void HoldHeadsetPads(uint32_t /*who*/, bool /*on*/) {}
bool HeadsetPadsUsedLast() { return false; }
} // namespace Libs::Controller
namespace Libs::LibNpTrophy2 {
std::optional<TrophyList> GetTrophyList() { return std::nullopt; }
} // namespace Libs::LibNpTrophy2

namespace Libs::Graphics {
int RestartExitCode() { return 75; }

static std::filesystem::path g_root;

static std::string Calls() {
	std::ifstream in(g_root / "calls");
	return {std::istreambuf_iterator<char>(in), {}};
}
template <class F>
static bool Soon(F done) {
	for (int i = 0; i < 500; i++) {
		if (done()) return true;
		usleep(10000);
	}
	return false;
}
static V2Page Now() { return V2Build(GetState()); }

static void MainRow() {
	const auto rows = V2MainRows();
	CHECK(rows.size() == 6 && rows[3] == V2Main::Benchmark && rows[4] == V2Main::Restart && rows[5] == V2Main::Exit);
	SetState({Page::Benchmark, BenchResults});
	V2Back(GetState());
	CHECK(GetState().page == Page::Main && GetState().selected == V2MainIndex(V2Main::Benchmark));
}

static void BenchmarkPage() {
	SetState({Page::Benchmark, BenchStart});
	auto p = Now();
	CHECK(p.title == "Benchmark" && p.rows.size() == 3 && p.warn.empty() && !p.on_accept && !p.card);
	CHECK(p.rows[0].label == "Start benchmark" && p.rows[2].label == "Results" && p.rows[2].submenu);
	CHECK(p.rows[1].label == "Record benchmark" && p.rows[1].value == "5 min" && p.rows[1].can_left && p.rows[1].can_right);
	// Left / Right on Record: 1 to 10 minutes, no wrap.
	V2Navigate(1, 0, false, false);
	CHECK(GetState().selected == BenchRecord);
	V2Navigate(0, 1, false, false);
	V2Navigate(0, 1, false, false);
	CHECK(Now().rows[1].value == "10 min" && !Now().rows[1].can_right);
	for (int i = 0; i < 6; i++) V2Navigate(0, -1, false, false);
	CHECK(Now().rows[1].value == "1 min" && !Now().rows[1].can_left);
	// The program says no: its words are on the page, the menu stays.
	V2Navigate(0, 0, true, false);
	CHECK(Soon([] { return !g_bench_starting.load() && !BenchMessage().empty(); }));
	p = Now();
	CHECK(p.warn.size() == 1 && p.warn[0] == "No save of this game yet." && p.rows[1].label == "Record benchmark");
	CHECK(GetState().page == Page::Benchmark && Calls() == "menu record 60\n");
}

static void ResultsPage() {
	SetState({Page::Benchmark, BenchResults});
	V2Navigate(0, 0, true, false);
	const auto shown = [](int index) {
		std::scoped_lock lock(g_mutex);
		return !g_bench_results.loading && g_bench_results.index == index && !g_bench_results.lines.empty();
	};
	CHECK(GetState().page == Page::BenchmarkResults && Soon([&] { return shown(0); }));
	auto p = Now();
	CHECK(p.title == "Benchmark results" && p.rows.size() == 1 && p.rows[0].label == "Clear all results" && p.warn.empty());
	CHECK(p.header.size() == 2 && p.header[0].starts_with("Run 1 of 2") && p.header[0].find("replay 0") != std::string::npos && p.header[1] == "Kyty: a -> b");
	{
		std::scoped_lock lock(g_mutex);
		const auto&      l = g_bench_results.lines;
		CHECK(l.size() == 4 && l[0].section && l[0].label == "Frames" && l[0].column == 0);
		CHECK(l[1].label == "Average" && l[1].value == "30.0 fps" && l[1].delta == "+1.0 fps" && l[1].flag == 'g');
		CHECK(l[2].section && l[2].column == 1 && l[3].column == 1 && l[3].flag == 0);
	}
	V2Navigate(0, 1, false, false); // newer than the newest: nothing
	CHECK(shown(0));
	V2Navigate(0, -1, false, false); // the older run
	CHECK(Soon([&] { return shown(1); }) && Now().header[0].starts_with("Run 2 of 2"));
	// Clear asks a second press; another key takes the question back.
	V2Navigate(0, 0, true, false);
	CHECK(Now().rows[0].value == "press again" && Now().warn.size() == 1 && Calls().find("clear") == std::string::npos);
	V2Navigate(1, 0, false, false);
	CHECK(Now().rows[0].value.empty() && Now().warn.empty());
	V2Navigate(0, 0, true, false);
	V2Navigate(0, 0, true, false);
	CHECK(Soon([] { return !g_bench_clearing.load() && BenchClearMessage() == "2 run(s) moved to the bin."; }));
	CHECK(Calls().find("clear\n") != std::string::npos);
	V2Navigate(0, 0, false, true);
	CHECK(GetState().page == Page::Benchmark && GetState().selected == BenchResults);
}
} // namespace Libs::Graphics

int main() {
	using namespace Libs::Graphics;
	g_root = std::filesystem::temp_directory_path() / ("kyty-benchmenu-" + std::to_string(::getpid()));
	std::filesystem::create_directories(g_root);
	const auto program = g_root / "bench.sh";
	std::ofstream(program) << "#!/bin/sh\ncd '" << g_root.string() << "' && echo \"$*\" >> calls\ncase $1 in\n"
	                       << "menu) echo 'No save of this game yet.'; exit 1 ;;\n"
	                       << "results) printf '!%s 2\\n@replay %s\\n=Kyty: a -> b\\n# Frames\\nAverage\\t30.0 fps\\t+1.0 fps\\tg\\n|\\n# Machine\\nGPU\\t70 C\\n' \"$2\" \"$2\" ;;\n"
	                       << "clear) echo '2 run(s) moved to the bin.' ;;\nesac\n";
	std::filesystem::permissions(program, std::filesystem::perms::owner_all);
	setenv("KYTY_MENU_BENCHMARK", program.c_str(), 1);
	unsetenv("KYTY_BENCH_SESSION");
	BenchmarkPage();
	ResultsPage();
	MainRow();
	std::filesystem::remove_all(g_root);
	std::puts("benchmark menu tests passed");
	std::fflush(stdout);
	_exit(0);
}
