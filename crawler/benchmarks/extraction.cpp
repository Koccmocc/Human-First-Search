#include "hfs/crawl.hpp"
#include "hfs/html_input.hpp"
#include "hfs/jsonl.hpp"
#include "hfs/page_identity.hpp"

#include <nlohmann/json.hpp>

#include <array>
#include <charconv>
#include <chrono>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <psapi.h>
#elif defined(__linux__) || defined(__APPLE__)
#include <sys/resource.h>
#endif

namespace {

using Clock = std::chrono::steady_clock;
using Milliseconds = std::chrono::duration<double, std::milli>;
constexpr std::string_view page_url{"https://benchmark.invalid/page"};
constexpr std::string_view media_type{"text/html; charset=utf-8"};
constexpr std::size_t warmup_iterations{5};
constexpr std::array stage_names{"validate", "parse", "extract", "links", "language",
                                  "identity", "jsonl", "destroy_dom"};
using Timings = std::array<double, stage_names.size()>;

struct Result {
    std::size_t text_bytes{};
    std::size_t link_candidates{};
    std::size_t jsonl_bytes{};
    std::string text_hash;
    bool operator==(const Result&) const = default;
};

template<class Action>
void measure(double& milliseconds, Action&& action)
{
    const auto start = Clock::now();
    action();
    milliseconds += Milliseconds{Clock::now() - start}.count();
}

auto process(std::string_view html, Timings& timings) -> Result
{
    measure(timings[0], [&] {
        if (hfs::check_html_input(media_type, html) != hfs::HtmlInputStatus::ready) {
            throw std::runtime_error{"Input must be supported UTF-8 HTML"};
        }
    });
    std::optional<hfs::HtmlDocument> document;
    measure(timings[1], [&] {
        auto document_html = html;
        if (document_html.starts_with("\xEF\xBB\xBF")) {
            document_html.remove_prefix(3); // Match the crawl loop's BOM handling.
        }
        document.emplace(document_html);
    });
    hfs::CrawledPage page;
    page.url = page_url;
    page.http_status = 200;
    page.content_type = media_type;
    page.requested_urls.emplace_back(page_url);
    // Keep serialization deterministic; this is not an observed network fetch.
    page.fetched_at = std::chrono::system_clock::time_point{};
    measure(timings[2], [&] {
        page.title = document->title();
        auto extracted = document->main_text();
        page.text = std::move(extracted.text);
        page.text_source = extracted.source;
        if (page.text.empty()) {
            throw std::runtime_error{"Input has no extractable text"};
        }
    });
    Result result;
    measure(timings[3], [&] { result.link_candidates = document->links().size(); });
    measure(timings[4], [&] { page.language = hfs::detect_language(page.text); });
    measure(timings[5], [&] {
        auto identity = hfs::make_page_identity(page.url, page.text);
        if (!identity) {
            throw std::runtime_error{"Benchmark URL identity failed"};
        }
        page.page_id = std::move(identity->page_id);
        page.text_hash = std::move(identity->text_hash);
    });
    measure(timings[6], [&] {
        std::ostringstream output;
        hfs::write_page_jsonl(output, page);
        result.jsonl_bytes = output.view().size();
    });
    // Include DOM destruction explicitly, rather than hiding it outside the timer.
    measure(timings[7], [&] { document.reset(); });
    result.text_bytes = page.text.size();
    result.text_hash = std::move(page.text_hash);
    return result;
}

auto read_html(const char* path) -> std::string
{
    std::ifstream input{path, std::ios::binary | std::ios::ate};
    const auto size = input.tellg();
    // Match the crawler's default response cap and reject failed/oversized reads.
    if (size < 0 || size > std::streamoff{2 * 1024 * 1024}) {
        throw std::runtime_error{"Cannot read input, or input exceeds 2 MiB"};
    }
    std::string html(static_cast<std::size_t>(size), '\0');
    input.seekg(0);
    input.read(html.data(), static_cast<std::streamsize>(html.size()));
    if (!input) {
        throw std::runtime_error{"Could not read the complete input"};
    }
    return html;
}

auto peak_memory_bytes() -> std::optional<std::uint64_t>
{
#ifdef _WIN32
    PROCESS_MEMORY_COUNTERS counters{};
    if (!GetProcessMemoryInfo(GetCurrentProcess(), &counters, static_cast<DWORD>(sizeof(counters)))) {
        throw std::runtime_error{"GetProcessMemoryInfo failed"};
    }
    return static_cast<std::uint64_t>(counters.PeakWorkingSetSize);
#elif defined(__linux__) || defined(__APPLE__)
    rusage usage{};
    if (getrusage(RUSAGE_SELF, &usage) != 0 || usage.ru_maxrss < 0) {
        throw std::runtime_error{"getrusage failed"};
    }
#ifdef __APPLE__
    return static_cast<std::uint64_t>(usage.ru_maxrss); // Darwin reports bytes.
#else
    return static_cast<std::uint64_t>(usage.ru_maxrss) * 1024; // Linux reports KiB.
#endif
#else
    return std::nullopt;
#endif
}

constexpr auto memory_metric() -> std::string_view
{
#ifdef _WIN32
    return "peak_working_set";
#elif defined(__linux__) || defined(__APPLE__)
    return "peak_rss";
#else
    return "unavailable";
#endif
}

} // namespace

int main(int argc, char** argv)
{
    std::size_t iterations{1000};
    if (argc < 2 || argc > 3) {
        std::cerr << "Usage: hfs-extract-benchmark HTML_FILE [ITERATIONS: 1..100000]\n";
        return 2;
    }
    if (argc == 3) {
        const std::string_view value{argv[2]};
        const auto [end, error] = std::from_chars(value.data(), value.data() + value.size(), iterations);
        if (error != std::errc{} || end != value.data() + value.size() || iterations == 0 || iterations > 100000) {
            std::cerr << "Iterations must be an integer from 1 to 100000\n";
            return 2;
        }
    }
    try {
        const auto html = read_html(argv[1]);
        // Fingerprint the actual in-memory bytes, without reopening a mutable file.
        const auto input_identity = hfs::make_page_identity(page_url, html);
        if (!input_identity) {
            throw std::runtime_error{"Input fingerprint failed"};
        }
        Timings warmup{};
        const auto expected = process(html, warmup);
        for (std::size_t i{1}; i < warmup_iterations; ++i) {
            if (process(html, warmup) != expected) {
                throw std::runtime_error{"Warmup output changed"};
            }
        }
        Timings timings{};
        double elapsed_ms{};
        for (std::size_t i{}; i < iterations; ++i) {
            Result result;
            measure(elapsed_ms, [&] { result = process(html, timings); });
            if (result != expected) {
                throw std::runtime_error{"Measured output changed"};
            }
        }
        const auto peak_memory = peak_memory_bytes();
        if (elapsed_ms <= 0) {
            throw std::runtime_error{"Measured duration is below the clock resolution"};
        }
        nlohmann::json stages;
        for (std::size_t i{}; i < stage_names.size(); ++i) {
            stages[stage_names[i]] = timings[i];
        }
        const auto count = static_cast<double>(iterations);
        const nlohmann::json report{
            {"schema_version", 1}, {"benchmark", "offline-extraction-v1"},
            {"compiler", HFS_BENCHMARK_COMPILER}, {"build_type", HFS_BENCHMARK_BUILD_TYPE},
            {"platform", HFS_BENCHMARK_PLATFORM},
            {"extractor_version", hfs::html_extractor_version},
            {"language_detection_version", hfs::language_detection_version},
            {"input", {{"bytes", html.size()}, {"sha256", input_identity->text_hash}}},
            {"iterations", iterations}, {"warmup_iterations", warmup_iterations},
            {"elapsed_ms", elapsed_ms}, {"ms_per_iteration", elapsed_ms / count},
            {"iterations_per_second", count * 1000 / elapsed_ms},
            {"input_mib_per_second", static_cast<double>(html.size()) * count * 1000 / elapsed_ms / (1024 * 1024)},
            {"stages_ms", stages},
            {"memory_metric", memory_metric()},
            {"peak_process_memory_bytes", peak_memory ? nlohmann::json(*peak_memory) : nlohmann::json(nullptr)},
            {"result", {{"text_bytes", expected.text_bytes}, {"text_hash", expected.text_hash},
                        {"link_candidates", expected.link_candidates}, {"jsonl_bytes", expected.jsonl_bytes}}}};
        std::cout << report.dump(2) << '\n';
        return std::cout ? 0 : 1;
    } catch (const std::exception& error) {
        std::cerr << "benchmark: " << error.what() << '\n';
        return 1;
    }
}
