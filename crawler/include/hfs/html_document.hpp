#pragma once

#include <memory>
#include <string>
#include <string_view>
#include <vector>

namespace hfs {

inline constexpr std::string_view html_extractor_version{"semantic-text-v6"};

enum class HtmlTextSource { main, article, body, main_role, heading, title_container };

struct HtmlText {
    std::string text;
    HtmlTextSource source{HtmlTextSource::body};
};

// Owns a parsed DOM. The input must be UTF-8 and is borrowed only during parsing.
class HtmlDocument {
public:
    // Throws std::runtime_error on a Lexbor failure; malformed HTML is tolerated.
    explicit HtmlDocument(std::string_view html);
    ~HtmlDocument();

    HtmlDocument(const HtmlDocument&) = delete;
    auto operator=(const HtmlDocument&) -> HtmlDocument& = delete;
    HtmlDocument(HtmlDocument&&) noexcept;
    auto operator=(HtmlDocument&&) noexcept -> HtmlDocument&;

    // Returns an owning, whitespace-normalized title with HTML entities decoded.
    // Missing titles and moved-from documents produce an empty string.
    [[nodiscard]] auto title() const -> std::string;

    // Extracts body text, not main-article text or CSS-computed visible text.
    // Block boundaries become newlines; inline markup adds no extra spaces.
    [[nodiscard]] auto body_text() const -> std::string;

    // First nonempty HTML main, then article, then exact role="main".
    // Role matching trims HTML whitespace and requires the single lowercase value.
    // Otherwise try one h1, or one h2 if no h1 exists, outside skipped subtrees.
    // Select its following siblings in a body/div/section,
    // requiring 200 normalized UTF-8 bytes after the heading.
    // Before body fallback, try a unique direct body div/section beginning with the
    // document title in a block wrapper, with 200 bytes after that leading child.
    // One nested title wrapper is allowed; otherwise return filtered body.
    // Ignores nav/aside/footer, button/select and hidden subtrees, plus script/style/template.
    // Omitted controls separate adjacent words; forms and textareas are retained. This is a
    // semantic-container heuristic, without CSS evaluation or content scoring.
    [[nodiscard]] auto main_text() const -> HtmlText;

    // Returns decoded href values from HTML a/area elements in document order.
    // Keeps empty values and duplicates; URL resolution/filtering belongs elsewhere.
    [[nodiscard]] auto links() const -> std::vector<std::string>;

private:
    // Hide Lexbor types so callers do not depend on its headers or allocation API.
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

} // namespace hfs
