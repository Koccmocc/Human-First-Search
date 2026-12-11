#include "hfs/crawl.hpp"
#include "hfs/html_document.hpp"
#include "hfs/html_input.hpp"
#include "hfs/page_identity.hpp"
#include "hfs/export_filter.hpp"

#include <stdexcept>
#include <unordered_map>
#include <unordered_set>
#include <utility>

namespace hfs {

auto crawl(std::span<const std::string> seeds, std::vector<std::string> allowed_hosts,
           const PageConsumer& consume, const CrawlOptions& options) -> CrawlSummary
{
    if (!consume || !options.wall_now || !options.steady_now ||
        options.max_pages == 0 || options.max_targets == 0 || options.max_duration.count() <= 0) {
        throw std::invalid_argument{"Crawl requires a consumer, clocks and positive page/target/duration limits"};
    }
    if (options.language_policy != CrawlLanguagePolicy::english_only &&
        options.language_policy != CrawlLanguagePolicy::any) {
        throw std::invalid_argument{"Unknown crawl language policy"};
    }

    const ExportFilter export_filter{options.export_exclusions};
    const auto started = options.steady_now();
    UrlFrontier frontier{allowed_hosts, options.frontier};
    PageFetcher fetcher{std::move(allowed_hosts), options.robots, options.timing};
    CrawlSummary summary;
    for (const auto& seed : seeds) {
        if (frontier.add_seed(seed) != EnqueueResult::added) {
            ++summary.rejected_seeds;
        }
    }

    std::unordered_set<std::string> processed_urls;
    // Reuse language metadata for admitted text without retaining the text itself.
    std::unordered_map<std::string, LanguageResult> admitted_text_languages;
    const auto notify = [&options](const CrawlEvent& event) {
        if (options.on_event) {
            options.on_event(event);
        }
    };
    while (frontier.size() != 0) {
        if (summary.pages == options.max_pages) {
            summary.stop = CrawlStop::page_limit;
            break;
        }
        if (summary.targets_processed == options.max_targets) {
            summary.stop = CrawlStop::target_limit;
            break;
        }
        // Convert elapsed time down to milliseconds, avoiding an overflowing
        // conversion of very large user-supplied budgets to the clock's finer ticks.
        const auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(options.steady_now() - started);
        if (elapsed >= options.max_duration) {
            summary.stop = CrawlStop::duration_limit;
            break;
        }
        const auto target = frontier.pop();
        ++summary.targets_processed;
        CrawlEvent event;
        event.target = *target;
        // A previous redirect may already have processed this queued destination.
        if (processed_urls.contains(target->url)) {
            ++summary.duplicate_pages;
            event.outcome = CrawlOutcome::duplicate_url;
            event.final_url = target->url;
            notify(event);
            continue;
        }

        auto result = fetcher.fetch(target->url, options.http, options.max_redirects);
        auto* fetched = std::get_if<FetchResponse>(&result);
        if (fetched == nullptr) {
            ++summary.fetch_failures;
            event.outcome = CrawlOutcome::fetch_failed;
            if (const auto* error = std::get_if<HttpError>(&result)) {
                event.fetch_error = *error;
            } else {
                event.fetch_error = std::get<FetchError>(result);
            }
            notify(event);
            continue;
        }
        // Capture completion before HTML parsing, hashing or consumer work begins.
        const auto fetched_at = options.wall_now();
        const auto& response = fetched->response;
        event.final_url = fetched->final_url;
        event.http_status = response.status;
        if (response.status == 200) {
            event.html_input = check_html_input(response.content_type, response.body);
        }
        // Error pages and other media must not become HTML discovery sources.
        if (response.status != 200 || event.html_input != HtmlInputStatus::ready) {
            ++summary.skipped_responses;
            event.outcome = CrawlOutcome::response_skipped;
            notify(event);
            continue;
        }
        if (!processed_urls.insert(fetched->final_url).second) {
            ++summary.duplicate_pages;
            event.outcome = CrawlOutcome::duplicate_url;
            notify(event);
            continue;
        }

        std::string_view html{response.body};
        if (html.starts_with("\xEF\xBB\xBF")) {
            html.remove_prefix(3); // The encoding signature is not document text.
        }
        const HtmlDocument document{html};
        const CrawlTarget parent{fetched->final_url, target->depth};
        // Evaluate the final URL before language/text deduplication. Excluded content
        // must not consume a text hash that a later, exportable page may share.
        const bool excluded = export_filter.excludes(fetched->final_url);
        auto extracted = excluded ? HtmlText{} : document.main_text();
        if (excluded) {
            ++summary.excluded_pages;
            event.outcome = CrawlOutcome::export_excluded;
        } else if (extracted.text.empty()) {
            // Extraction has already normalized whitespace and removed ignored subtrees.
            ++summary.empty_texts;
            event.outcome = CrawlOutcome::empty_text;
        } else {
            std::optional<PageIdentity> identity;
            const auto require_identity = [&]() -> const PageIdentity& {
                if (!identity) {
                    identity = make_page_identity(fetched->final_url, extracted.text);
                    if (!identity) {
                        throw std::runtime_error{"Fetched page has no valid canonical URL for its ID"};
                    }
                }
                return *identity;
            };
            auto previous = admitted_text_languages.end();
            // An empty index cannot yield a hit; do not hash rejected text just
            // to search it. An admitted page still receives its identity below.
            if (!admitted_text_languages.empty()) {
                previous = admitted_text_languages.find(require_identity().text_hash);
            }
            event.language = previous == admitted_text_languages.end()
                ? detect_language(extracted.text) : previous->second;
            const auto& language = *event.language;
            if (options.language_policy == CrawlLanguagePolicy::english_only &&
                language.status != LanguageStatus::detected) {
                ++summary.unknown_language_pages;
                event.outcome = CrawlOutcome::unknown_language;
            } else if (options.language_policy == CrawlLanguagePolicy::english_only && language.code != "en") {
                ++summary.non_english_pages;
                event.outcome = CrawlOutcome::non_english;
            } else {
                if (previous == admitted_text_languages.end()) {
                    // Only admitted unique text uses the page budget and deduplication index.
                    const auto& page_identity = require_identity();
                    admitted_text_languages.emplace(page_identity.text_hash, language);
                    const CrawledPage page{fetched->final_url, document.title(), std::move(extracted.text),
                                           target->depth, response.status, response.content_type,
                                           std::move(fetched->requested_urls), page_identity.page_id, page_identity.text_hash,
                                           fetched_at, extracted.source, event.language};
                    consume(page);
                    ++summary.pages;
                    event.outcome = CrawlOutcome::page_delivered;
                } else {
                    ++summary.duplicate_texts;
                    event.outcome = CrawlOutcome::duplicate_text;
                }
            }
        }
        // Excluded, empty, duplicate or language-rejected text can still supply links.
        // Relative references belong to the final URL, not the redirect source.
        for (const auto& link : document.links()) {
            (void)frontier.add_link(parent, link);
        }
        // Report completion only after the consumer and link discovery succeeded.
        notify(event);
    }
    summary.pending_urls = frontier.size();
    summary.admission = frontier.admission_counts();
    return summary;
}

} // namespace hfs
