#include "hfs/html_document.hpp"

#include <lexbor/html/interfaces/document.h>
#include <lexbor/dom/interfaces/character_data.h>
#include <lexbor/dom/interfaces/element.h>

#include <cstdint>
#include <cstddef>
#include <optional>
#include <stdexcept>
#include <utility>

namespace hfs {

namespace {

constexpr std::size_t minimum_following_bytes{200};

auto is_block(std::uintptr_t tag) -> bool
{
    switch (tag) {
    case LXB_TAG_ADDRESS: case LXB_TAG_ARTICLE: case LXB_TAG_ASIDE:
    case LXB_TAG_BLOCKQUOTE: case LXB_TAG_BR: case LXB_TAG_DIV:
    case LXB_TAG_DL: case LXB_TAG_DT: case LXB_TAG_DD:
    case LXB_TAG_FIGCAPTION: case LXB_TAG_FIGURE: case LXB_TAG_FOOTER:
    case LXB_TAG_FORM: case LXB_TAG_H1: case LXB_TAG_H2: case LXB_TAG_H3:
    case LXB_TAG_H4: case LXB_TAG_H5: case LXB_TAG_H6: case LXB_TAG_HEADER:
    case LXB_TAG_HR: case LXB_TAG_LI: case LXB_TAG_MAIN: case LXB_TAG_NAV:
    case LXB_TAG_OL: case LXB_TAG_P: case LXB_TAG_PRE: case LXB_TAG_SECTION:
    case LXB_TAG_TABLE: case LXB_TAG_TD: case LXB_TAG_TH: case LXB_TAG_TR:
    case LXB_TAG_UL:
        return true;
    default:
        return false;
    }
}

// Delay separators until another character arrives, avoiding leading/trailing space.
class BodyText {
public:
    std::string value;

    void boundary() { separator_ = '\n'; }

    void append(std::string_view text)
    {
        for (std::size_t index = 0; index < text.size(); ++index) {
            const char character = text[index];
            const bool nbsp = text.substr(index, 2) == "\xC2\xA0";
            if (character == ' ' || character == '\t' || character == '\n' ||
                character == '\r' || character == '\f' || nbsp) {
                if (separator_ == '\0') {
                    separator_ = ' ';
                }
                if (nbsp) {
                    ++index;
                }
                continue;
            }
            if (separator_ != '\0' && !value.empty()) {
                value += separator_;
            }
            separator_ = '\0';
            value += character;
        }
    }

private:
    char separator_{};
};

auto skip_control_label(std::uintptr_t tag) -> bool
{
    // Keep forms and textareas: they may hold instructions or code examples.
    return tag == LXB_TAG_BUTTON || tag == LXB_TAG_SELECT;
}

auto skip_text(lxb_dom_node_t* node, bool semantic) -> bool
{
    if (node->type != LXB_DOM_NODE_TYPE_ELEMENT) {
        return false;
    }
    if (node->local_name == LXB_TAG_SCRIPT || node->local_name == LXB_TAG_STYLE ||
        node->local_name == LXB_TAG_TEMPLATE) {
        return true;
    }
    if (!semantic || node->ns != LXB_NS_HTML) {
        return false;
    }
    return node->local_name == LXB_TAG_NAV || node->local_name == LXB_TAG_ASIDE ||
           node->local_name == LXB_TAG_FOOTER || skip_control_label(node->local_name) ||
           lxb_dom_element_has_attribute(lxb_dom_interface_element(node),
               reinterpret_cast<const lxb_char_t*>("hidden"), 6);
}

// A non-null first must be a direct child of root; traversal still stops at root.
auto extract_text(lxb_dom_node_t* root, bool semantic, lxb_dom_node_t* first = nullptr) -> std::string
{
    if (root == nullptr || skip_text(root, semantic)) {
        return {};
    }
    BodyText output;
    auto* node = first == nullptr ? root->first_child : first;
    // Walk parent/sibling links instead of recursing on untrusted HTML depth.
    while (node != nullptr) {
        const bool element = node->type == LXB_DOM_NODE_TYPE_ELEMENT;
        const bool skip = skip_text(node, semantic);
        if (element && is_block(node->local_name)) {
            output.boundary();
        }
        if (semantic && skip && skip_control_label(node->local_name)) {
            // Omitted inline controls still separate the surrounding words.
            output.append(" ");
        }
        if (node->type == LXB_DOM_NODE_TYPE_TEXT) {
            const auto& data = lxb_dom_interface_character_data(node)->data;
            if (data.length != 0) {
                output.append({reinterpret_cast<const char*>(data.data), data.length});
            }
        }
        if (!skip && node->first_child != nullptr) {
            node = node->first_child;
            continue;
        }
        while (node->next == nullptr) {
            node = node->parent;
            if (node == root) {
                return output.value;
            }
            if (node->type == LXB_DOM_NODE_TYPE_ELEMENT && is_block(node->local_name)) {
                output.boundary();
            }
        }
        if (node->type == LXB_DOM_NODE_TYPE_ELEMENT && is_block(node->local_name)) {
            output.boundary();
        }
        node = node->next;
    }
    return output.value;
}

auto has_main_role(lxb_dom_node_t* node) -> bool
{
    std::size_t length{};
    const auto* value = lxb_dom_element_get_attribute(lxb_dom_interface_element(node),
        reinterpret_cast<const lxb_char_t*>("role"), 4, &length);
    if (value == nullptr) {
        return false;
    }
    const std::string_view role{reinterpret_cast<const char*>(value), length};
    constexpr std::string_view whitespace{" \t\n\r\f"};
    const auto first = role.find_first_not_of(whitespace);
    if (first == std::string_view::npos) {
        return false;
    }
    // Limit this heuristic to an exact single role; lists need full ARIA role resolution.
    return role.substr(first, role.find_last_not_of(whitespace) - first + 1) == "main";
}

auto matches_source(lxb_dom_node_t* node, HtmlTextSource source) -> bool
{
    switch (source) {
    case HtmlTextSource::main: return node->local_name == LXB_TAG_MAIN;
    case HtmlTextSource::article: return node->local_name == LXB_TAG_ARTICLE;
    case HtmlTextSource::main_role: return has_main_role(node);
    case HtmlTextSource::body: return false;
    case HtmlTextSource::heading: return false;
    case HtmlTextSource::title_container: return false;
    }
    return false;
}

auto select_text(lxb_dom_node_t* root, HtmlTextSource source)
    -> std::optional<HtmlText>
{
    auto* node = root->first_child;
    while (node != nullptr) {
        bool descend = !skip_text(node, true);
        if (descend && node->type == LXB_DOM_NODE_TYPE_ELEMENT &&
            node->ns == LXB_NS_HTML && matches_source(node, source)) {
            auto text = extract_text(node, true);
            if (!text.empty()) {
                return HtmlText{std::move(text), source};
            }
            // An empty candidate's descendants cannot yield text under these same
            // filters. Skip them to avoid rescanning deeply nested empty candidates.
            descend = false;
        }
        if (descend && node->first_child != nullptr) {
            node = node->first_child;
            continue;
        }
        while (node->next == nullptr) {
            node = node->parent;
            if (node == root) {
                return std::nullopt;
            }
        }
        node = node->next;
    }
    return std::nullopt;
}

auto select_heading_text(lxb_dom_node_t* root) -> std::optional<HtmlText>
{
    lxb_dom_node_t* heading{};
    lxb_dom_node_t* secondary{};
    bool multiple_secondary{};
    auto* node = root->first_child;
    // A present h1 always governs selection, even when it later fails the content gate.
    // Track h2 only as a fallback for documents with no non-skipped h1.
    // This scan and the bounded number of extraction passes stay iterative and linear.
    while (node != nullptr) {
        const bool descend = !skip_text(node, true);
        if (descend && node->type == LXB_DOM_NODE_TYPE_ELEMENT && node->ns == LXB_NS_HTML &&
            node->local_name == LXB_TAG_H1) {
            if (heading != nullptr) {
                return std::nullopt;
            }
            heading = node;
        }
        if (descend && node->type == LXB_DOM_NODE_TYPE_ELEMENT && node->ns == LXB_NS_HTML &&
            node->local_name == LXB_TAG_H2) {
            if (secondary != nullptr) {
                multiple_secondary = true;
            } else {
                secondary = node;
            }
        }
        if (descend && node->first_child != nullptr) {
            node = node->first_child;
            continue;
        }
        while (node->next == nullptr) {
            node = node->parent;
            if (node == root) {
                node = nullptr;
                break;
            }
        }
        if (node != nullptr) {
            node = node->next;
        }
    }
    if (heading == nullptr && !multiple_secondary) {
        heading = secondary;
    }
    if (heading == nullptr || heading->next == nullptr) {
        return std::nullopt;
    }
    auto* parent = heading->parent;
    if (parent->ns != LXB_NS_HTML || (parent->local_name != LXB_TAG_BODY &&
        parent->local_name != LXB_TAG_DIV && parent->local_name != LXB_TAG_SECTION)) {
        return std::nullopt;
    }
    auto title = extract_text(heading, true);
    if (title.empty()) {
        return std::nullopt;
    }
    auto following = extract_text(parent, true, heading->next);
    // A title wrapper or tiny teaser is insufficient evidence to discard the rest
    // of the body. This byte threshold is independent of language admission.
    if (following.size() < minimum_following_bytes) {
        return std::nullopt;
    }
    title += '\n'; // Both heading levels are block boundaries under existing normalization.
    title += following;
    return HtmlText{std::move(title), HtmlTextSource::heading};
}

auto is_title_container(lxb_dom_node_t* node) -> bool
{
    return node->type == LXB_DOM_NODE_TYPE_ELEMENT && node->ns == LXB_NS_HTML &&
        (node->local_name == LXB_TAG_DIV || node->local_name == LXB_TAG_SECTION ||
         node->local_name == LXB_TAG_HEADER);
}

auto first_text_child(lxb_dom_node_t* root) -> lxb_dom_node_t*
{
    for (auto* child = root->first_child; child != nullptr; child = child->next) {
        if (skip_text(child, true)) {
            continue;
        }
        if (child->type == LXB_DOM_NODE_TYPE_TEXT) {
            const auto& data = lxb_dom_interface_character_data(child)->data;
            BodyText text;
            if (data.length != 0) {
                text.append({reinterpret_cast<const char*>(data.data), data.length});
            }
            if (!text.value.empty()) {
                return child; // Do not jump over a real introduction looking for a title.
            }
        } else if (child->type == LXB_DOM_NODE_TYPE_ELEMENT && !extract_text(child, true).empty()) {
            return child;
        }
    }
    return nullptr;
}

auto matches_title(lxb_dom_node_t* node, std::string_view title) -> bool
{
    if (node == nullptr || node->type != LXB_DOM_NODE_TYPE_ELEMENT || node->ns != LXB_NS_HTML) {
        return false;
    }
    const auto tag = node->local_name;
    if (!is_title_container(node) && tag != LXB_TAG_H1 && tag != LXB_TAG_H2 &&
        tag != LXB_TAG_H3 && tag != LXB_TAG_H4 && tag != LXB_TAG_H5 && tag != LXB_TAG_H6) {
        return false;
    }
    BodyText normalized;
    normalized.append(extract_text(node, true));
    return normalized.value == title;
}

auto select_title_container(lxb_dom_node_t* body, std::string_view document_title) -> std::optional<HtmlText>
{
    BodyText title;
    title.append(document_title);
    if (title.value.empty()) {
        return std::nullopt;
    }
    std::optional<HtmlText> selected;
    for (auto* node = body->first_child; node != nullptr; node = node->next) {
        if (!is_title_container(node) || node->local_name == LXB_TAG_HEADER || skip_text(node, true)) {
            continue;
        }
        auto* first = first_text_child(node);
        if (first == nullptr || first->next == nullptr) {
            continue;
        }
        bool titled = matches_title(first, title.value);
        if (!titled && is_title_container(first)) {
            // Allow one leading wrapper around the title (for example title + TOC).
            // Bounded unwrapping over disjoint body children keeps total work linear.
            titled = matches_title(first_text_child(first), title.value);
        }
        if (!titled || extract_text(node, true, first->next).size() < minimum_following_bytes) {
            continue;
        }
        if (selected) {
            return std::nullopt; // Several matching regions are ambiguous.
        }
        selected = HtmlText{extract_text(node, true), HtmlTextSource::title_container};
    }
    return selected;
}

} // namespace

struct HtmlDocument::Impl {
    std::unique_ptr<lxb_html_document_t, decltype(&lxb_html_document_destroy)>
        document{lxb_html_document_create(), &lxb_html_document_destroy};
};

HtmlDocument::HtmlDocument(std::string_view html)
    : impl_{std::make_unique<Impl>()}
{
    if (!impl_->document) {
        throw std::runtime_error{"Could not allocate an HTML document"};
    }

    // A default string_view may have a null data pointer, even with zero length.
    const auto* bytes = reinterpret_cast<const lxb_char_t*>(html.empty() ? "" : html.data());
    const auto status = lxb_html_document_parse(impl_->document.get(), bytes, html.size());
    if (status != LXB_STATUS_OK) {
        // impl_ releases the DOM even when construction exits with an exception.
        throw std::runtime_error{"Could not parse HTML document"};
    }
}

// Define these where Impl is complete: unique_ptr needs its destructor here.
HtmlDocument::~HtmlDocument() = default;
HtmlDocument::HtmlDocument(HtmlDocument&&) noexcept = default;
auto HtmlDocument::operator=(HtmlDocument&&) noexcept -> HtmlDocument& = default;

auto HtmlDocument::title() const -> std::string
{
    if (!impl_) {
        return {};
    }

    std::size_t length{};
    const auto* text = lxb_html_document_title(impl_->document.get(), &length);
    if (text == nullptr) {
        return {};
    }

    // Lexbor owns text; copy it before the document can be destroyed or moved.
    return {reinterpret_cast<const char*>(text), length};
}

auto HtmlDocument::body_text() const -> std::string
{
    if (!impl_) {
        return {};
    }
    auto* body = lxb_html_document_body_element(impl_->document.get());
    return extract_text(lxb_dom_interface_node(body), false);
}

auto HtmlDocument::main_text() const -> HtmlText
{
    if (!impl_) {
        return {};
    }
    auto* body = lxb_dom_interface_node(lxb_html_document_body_element(impl_->document.get()));
    if (body == nullptr || skip_text(body, true)) {
        return {};
    }
    if (auto selected = select_text(body, HtmlTextSource::main)) {
        return std::move(*selected);
    }
    if (auto selected = select_text(body, HtmlTextSource::article)) {
        return std::move(*selected);
    }
    if (has_main_role(body)) {
        auto text = extract_text(body, true);
        if (!text.empty()) {
            return HtmlText{std::move(text), HtmlTextSource::main_role};
        }
    }
    if (auto selected = select_text(body, HtmlTextSource::main_role)) {
        return std::move(*selected);
    }
    if (auto selected = select_heading_text(body)) {
        return std::move(*selected);
    }
    if (auto selected = select_title_container(body, title())) {
        return std::move(*selected);
    }
    return HtmlText{extract_text(body, true), HtmlTextSource::body};
}

auto HtmlDocument::links() const -> std::vector<std::string>
{
    std::vector<std::string> result;
    if (!impl_) {
        return result;
    }

    auto* root = lxb_dom_interface_node(impl_->document.get());
    auto* node = root->first_child;
    while (node != nullptr) {
        const bool html_element = node->type == LXB_DOM_NODE_TYPE_ELEMENT &&
            node->ns == LXB_NS_HTML;
        if (html_element && (node->local_name == LXB_TAG_A || node->local_name == LXB_TAG_AREA)) {
            std::size_t length{};
            const auto* href = lxb_dom_element_get_attribute(
                lxb_dom_interface_element(node),
                reinterpret_cast<const lxb_char_t*>("href"), 4, &length);
            if (href != nullptr) {
                // Copy the decoded attribute so the result can outlive the DOM.
                result.emplace_back(reinterpret_cast<const char*>(href), length);
            } else if (lxb_dom_element_has_attribute(lxb_dom_interface_element(node),
                           reinterpret_cast<const lxb_char_t*>("href"), 4)) {
                // A valueless href can have a null value while the attribute exists.
                result.emplace_back();
            }
        }

        // Template contents are inert; do not treat them as navigation links.
        const bool skip = html_element && node->local_name == LXB_TAG_TEMPLATE;
        if (!skip && node->first_child != nullptr) {
            node = node->first_child;
            continue;
        }
        while (node->next == nullptr) {
            node = node->parent;
            if (node == root) {
                return result;
            }
        }
        node = node->next;
    }
    return result;
}

} // namespace hfs
