#!/usr/bin/env python3
"""Text to read (story screens, loading tips, conversations, tips, quest and skill descriptions) larger than the menus' labels,
and scrolled where it does not fit. Run after patch_load_vita.py; safe to re-run.

usage: patch_text_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])

def edit(path, *pairs):
    p = root / path; s = first = p.read_text(encoding="utf-8")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != first: p.write_text(s, encoding="utf-8")

edit("src/render/text_scale.h",
     ("float ui_text_size_scale(int text_size);\n", """float ui_text_size_scale(int text_size);

/// PORT: over ui_text_scale(), for paragraphs: a small screen held in the hands wants them larger than
/// the labels, whose boxes have no room to give. What then does not fit is scrolled.
float ui_reading_scale();
"""))
edit("src/render/menu_chrome.cpp",
     ("float ui_text_size_scale(int text_size) {\n", """float ui_reading_scale() {
#if defined(TL_PLATFORM_VITA)
    return 1.4f;
#else
    return 1.0f;
#endif
}

float ui_text_size_scale(int text_size) {
"""))
edit("src/render/text_layout.h",
     ("/// Split `text` into lines that fit `width`, breaking at spaces.\n", """/// PORT: which line of a text too long for its window is at the top, moved by the right stick.
struct LineScroll {
    int at = 0;
    int most = 0;  ///< the last line that can be at the top; 0 for a text that fits
    float wait = 0.0f;

    void reset() { *this = LineScroll{}; }
    /// The text is `lines` long in a window of `rows`; returns how many rows it gets: one is kept
    /// for the hint when it does not fit.
    int fit(int lines, int rows) {
        rows = rows < 2 ? 2 : rows;
        const int shown = lines > rows ? rows - 1 : rows;
        most = lines > shown ? lines - shown : 0;
        at = at < 0 ? 0 : at > most ? most : at;
        return shown;
    }
    /// `stick` is the right stick's, up positive. True when the text has moved.
    bool step(float delta, float stick) {
        const int way = stick > 0.4f ? -1 : stick < -0.4f ? 1 : 0;
        if (way == 0 || most == 0) {
            wait = 0.0f;
            return false;
        }
        wait -= delta;
        if (wait > 0.0f) return false;
        wait = 0.13f;
        const int before = at;
        at = at + way < 0 ? 0 : at + way > most ? most : at + way;
        return at != before;
    }
};
inline constexpr const char* kScrollHint = "(right stick: more)";
inline constexpr const char* kScrollHintEnd = "(right stick: back)";

/// Split `text` into lines that fit `width`, breaking at spaces.
"""))

# 1. The story screens: a taller window, larger text, and once the crawl is at rest a text that runs past the window goes
# on by itself at reading speed, or by the right stick.
edit("src/render/cinematic_menu.h",
     ("    float window_height_px_", "    /// PORT: how far a text taller than its window has been scrolled, and how far it can be, in\n"
      "    /// viewport heights; the seconds before it moves by itself.\n"
      "    float scrolled_rel_ = 0.0f;\n    float scroll_most_rel_ = 0.0f;\n    float scroll_wait_ = 0.0f;\n"
      "    float window_height_px_"))
edit("src/render/cinematic_menu.cpp",
     ("""    const float box_top_y = 464.0f * scale;
""", """#if defined(TL_PLATFORM_VITA)
    const float box_top_y = 364.0f * scale;  // larger text, so more room for it
#else
    const float box_top_y = 464.0f * scale;
#endif
"""),
     ("    constexpr float kTextPoints = 11.0f;\n", "    const float kTextPoints = 11.0f * ui_reading_scale();\n"),
     ("""    if (text_h_rel > box_h_rel_) {
        TL_LOG_WARN(""", """    // PORT: what runs under the bottom bar is scrolled into view.
    const float shown_rel = 1.0f - 89.0f * scale / down - box_top_rel_ - line_height_rel_ * 0.3f;
    scrolled_rel_ = 0.0f;
    scroll_most_rel_ = std::max(0.0f, text_h_rel - shown_rel);
    if (scroll_most_rel_ > 0.0f) scroll_most_rel_ += line_step_rel_ * 0.3f;
    scroll_wait_ = 5.0f;
    if (text_h_rel > box_h_rel_) {
        TL_LOG_INFO("""),
     ("    const float text_top_rel = box_top_rel_ + offset_pixels / down;\n",
      "    const float text_top_rel = box_top_rel_ + offset_pixels / down - scrolled_rel_;\n"),
     ("""        line.text->show();
        if (line.shadow) line.shadow->show();
        line.text->setColour(Ogre::ColourValue(1.0f, 1.0f, 1.0f, 1.0f));
""", """        // PORT: a line scrolled past the window's top fades out over its own height.
        const float there = std::clamp((y - box_top_rel_) / line_step_rel_ + 1.0f, 0.0f, 1.0f);
        if (there <= 0.0f) {
            line.text->hide();
            if (line.shadow) line.shadow->hide();
            continue;
        }
        line.text->show();
        if (line.shadow) line.shadow->show();
        line.text->setColour(Ogre::ColourValue(1.0f, 1.0f, 1.0f, there));
"""),
     ("            line.shadow->setColour(Ogre::ColourValue(0.0f, 0.0f, 0.0f, 0.85f));\n            line.shadow->setPosition(",
      "            line.shadow->setColour(Ogre::ColourValue(0.0f, 0.0f, 0.0f, 0.85f * there));\n            line.shadow->setPosition("),
     ("""    const bool was_finished = crawl_.finished();
""", """    const bool was_finished = crawl_.finished();
    if (was_finished && scroll_most_rel_ > 0.0f) {
        if (std::abs(input.zoom) > 0.25f) {
            scrolled_rel_ -= input.zoom * delta * 8.0f * line_step_rel_;
            scroll_wait_ = 5.0f;
        } else if (scroll_wait_ > 0.0f) {
            scroll_wait_ -= delta;
        } else {
            scrolled_rel_ += delta * 0.45f * line_step_rel_;  // about 150 words a minute
        }
        scrolled_rel_ = std::clamp(scrolled_rel_, 0.0f, scroll_most_rel_);
    }
"""))

# 2. Loading tips. Nothing moves while a level loads, so these fit the bar: as large as they can be.
edit("src/render/loading_screen.cpp",
     ("""    const std::vector<std::string> lines =
        wrap_text(tip_->getFont(), tips_[which], 1.0f,
                  kFontSize * points_to_char_pixels() / kNativeHeight, across, down);
""", """    float line = kFontSize * ui_reading_scale() * points_to_char_pixels() / kNativeHeight;
    std::vector<std::string> lines;
    for (const float least = line * 0.6f;; line *= 0.95f) {
        lines = wrap_text(tip_->getFont(), tips_[which], 0.96f, line, across, down);
        if (line <= least || line * static_cast<float>(lines.size()) * down <= 82.0f * scale) break;
    }
"""),
     ("""    const float block = kFontSize * points_to_char_pixels() / kNativeHeight * 1.35f *
                        static_cast<float>(lines.size());
""", """    const float block = line * static_cast<float>(lines.size());
"""),
     ("    set_char_height(tip_, kFontSize * points_to_char_pixels() / kNativeHeight);\n    tip_->setCaption(body);\n",
      "    set_char_height(tip_, line);\n    tip_->setCaption(body);\n"))

# 3. Conversations and quest offers.
edit("src/render/quest_dialog.h",
     ("    /// Toggle the reward row, which is what the left stick does.\n", "    /// PORT: a text too long for the window, moved by the right stick (up positive).\n"
      "    void scroll_text(float delta, float stick);\n\n    /// Toggle the reward row, which is what the left stick does.\n"),
     ("    QuestOfferState state_;\n", "    QuestOfferState state_;\n    LineScroll scroll_;\n"))
p = root / "src/render/quest_dialog.h"; s = p.read_text(encoding="utf-8")
if "render/text_layout.h" not in s:
    at = s.index("#include "); p.write_text(s[:at] + '#include "render/text_layout.h"\n' + s[at:], encoding="utf-8")
edit("src/render/quest_dialog.cpp",
     ("void QuestDialogScreen::set_state(const QuestOfferState& state) {\n    state_ = state;\n",
      "void QuestDialogScreen::set_state(const QuestOfferState& state) {\n    if (state.text != state_.text) scroll_.reset();\n    state_ = state;\n"),
     ("void QuestDialogScreen::toggle_rewards() {\n", "void QuestDialogScreen::scroll_text(float delta, float stick) {\n"
      "    if (built_ && scroll_.step(delta, stick)) lay_out_body();\n}\n\nvoid QuestDialogScreen::toggle_rewards() {\n"),
     ("    const float line = points * ui_points_to_pixels() * scale_ / down;\n\n    Ogre::FontPtr font",
      "    // PORT: its text is authored larger than the other paragraphs, so it grows by less.\n    const float reading = 1.0f + (ui_reading_scale() - 1.0f) * 0.4f;\n    const float line = points * reading * ui_points_to_pixels() * scale_ / down;\n\n    Ogre::FontPtr font"),
     ("    const float leading = line * 1.35f;\n", """    const float leading = line * (ui_reading_scale() > 1.0f ? 1.15f : 1.35f);

    // PORT: down to the rewards or the buttons; a longer text is scrolled.
    float room = 0.0f;
    for (const char* below : {"RewardGoldBox", "RewardXPBox", "RewardFameBox", "ItemBkg1", "Accept",
                              "Ok", "RewardsTooltip"}) {
        const int at = find_widget(below);
        if (at < 0) continue;
        const Node& node = nodes_[static_cast<size_t>(at)];
        if (is_hidden(at) || node.top <= box.top) continue;
        const float above = node.top - box.top - line * 0.05f;
        room = room > 0.0f ? std::min(room, above) : above;
    }
    if (room <= 0.0f) room = box.height;
    const int shown = scroll_.fit(static_cast<int>(lines.size()), static_cast<int>(room / leading));
    const size_t first = static_cast<size_t>(scroll_.at);
    lines = std::vector<std::vector<TextSpan>>(
        lines.begin() + static_cast<std::ptrdiff_t>(first),
        lines.begin() + static_cast<std::ptrdiff_t>(
                            std::min(lines.size(), first + static_cast<size_t>(shown))));
    if (scroll_.most > 0) {
        TextSpan hint;
        hint.text = scroll_.at < scroll_.most ? kScrollHint : kScrollHintEnd;
        hint.x = box.width - measure_text(font, hint.text, line, across, down);
        hint.coloured = true;
        hint.a = 1.0f;
        hint.r = 0.75f;
        hint.g = 0.70f;
        hint.b = 0.60f;
        while (lines.size() < static_cast<size_t>(shown)) lines.emplace_back();
        lines.push_back({hint});
    }
"""),
     ("    const std::vector<std::vector<TextSpan>> lines =\n        wrap_runs(font, tl::core::markup_runs(state_.text)",
      "    std::vector<std::vector<TextSpan>> lines =\n        wrap_runs(font, tl::core::markup_runs(state_.text)"))
edit("src/render/renderer_player.cpp",
     ("        // DIVERGENCE: the speaker's highlight goes out while the\n", "        quest_dialog.scroll_text(delta, in.zoom);\n\n        // DIVERGENCE: the speaker's highlight goes out while the\n"),
     ("    if (tip_open) {\n        if (in.skip && !skip_held) {\n", "    if (tip_open) {\n        tip_screen.scroll_text(delta, in.zoom);\n        if (in.skip && !skip_held) {\n"),
     ("    if (inventory_menu.visible()) {\n        update_character_preview(delta);\n",
      "    if (inventory_menu.visible()) {\n        if (inventory_menu.scroll_text(delta, in.zoom)) update_menu();\n        update_character_preview(delta);\n"))

# 4. The tip window: a wrapped text, larger and scrolled.
edit("src/render/layout_screen.h",
     ("    void refresh() { layout(); }\n", "    void refresh() { layout(); }\n"
      "    /// PORT: `widget`'s wrapped text at the reading size, scrolled when it does not fit.\n"
      "    void set_reading(const std::string& widget) { reading_ = widget; }\n"
      "    void scroll_text(float delta, float stick) {\n        if (visible_ && scroll_.step(delta, stick)) layout();\n    }\n"
      "    void scroll_to_top() { scroll_.reset(); }\n"),
     ("    std::string tag_;\n", "    std::string tag_;\n    std::string reading_;\n    LineScroll scroll_;\n"))
p = root / "src/render/layout_screen.h"; s = p.read_text(encoding="utf-8")
if "render/text_layout.h" not in s:
    at = s.index("#include "); p.write_text(s[:at] + '#include "render/text_layout.h"\n' + s[at:], encoding="utf-8")
edit("src/render/layout_screen.cpp",
     ("        const float line = node.points * ui_points_to_pixels() * scale;\n        std::vector<std::string> lines;\n",
      "        const bool reading = !reading_.empty() && node.widget == reading_;\n"
      "        const float line =\n            node.points * (reading ? ui_reading_scale() : 1.0f) * ui_points_to_pixels() * scale;\n"
      "        std::vector<std::string> lines;\n"),
     ("""        } else {
            lines.push_back(node.caption);
        }
        std::string joined;
""", """            if (reading) {
                const size_t shown = static_cast<size_t>(
                    scroll_.fit(static_cast<int>(lines.size()), static_cast<int>(tall / line)));
                if (scroll_.most > 0) {
                    const auto first = lines.begin() + scroll_.at;
                    lines = std::vector<std::string>(first, first + static_cast<std::ptrdiff_t>(shown));
                    lines.push_back(scroll_.at < scroll_.most ? kScrollHint : kScrollHintEnd);
                }
            }
        } else {
            lines.push_back(node.caption);
        }
        std::string joined;
"""))
edit("src/render/renderer_tips.cpp",
     ("    tip_screen.set_caption(\"Dialog\", shown.text);\n", "    tip_screen.set_reading(\"Dialog\");\n    tip_screen.scroll_to_top();\n    tip_screen.set_caption(\"Dialog\", shown.text);\n"))

# 5. The quest log's description and the skills'.
edit("src/render/inventory_menu.h",
     ("    std::vector<Node> nodes_;\n", "    /// PORT: the description on show, scrolled by the right stick.\n    LineScroll read_scroll_;\n    std::string read_text_;\n"
      "    /// A new text starts at its top.\n    void now_reading(const std::string& text) {\n        if (text == read_text_) return;\n        read_text_ = text;\n        read_scroll_.reset();\n    }\n\n    std::vector<Node> nodes_;\n"),
     ("    bool visible() const { return visible_; }\n", "    bool visible() const { return visible_; }\n"
      "    /// PORT: the right stick (up positive) on the open tab's long text; true when it has moved.\n"
      "    bool scroll_text(float delta, float stick) { return read_scroll_.step(delta, stick); }\n"))
p = root / "src/render/inventory_menu.h"; s = p.read_text(encoding="utf-8")
if "render/text_layout.h" not in s:
    at = s.index("#include "); p.write_text(s[:at] + '#include "render/text_layout.h"\n' + s[at:], encoding="utf-8")
edit("src/render/inventory_menu.cpp",
     ("        node.points = font_points(object.string_or(\"FONT\", \"Serif\"));\n", """        node.points = font_points(object.string_or("FONT", "Serif"));
        if (node.widget == "quest/questdetails" || node.widget == "skills/SkillDescriptionText" ||
            node.widget == "skills/SkillDescriptionTextNext") {
            node.points *= ui_reading_scale();
        }
"""),
     ("""        set_widget_text("quest/questtitle", "");
        set_widget_text("quest/questdetails", "");
""", """        set_widget_text("quest/questtitle", "");
        set_widget_text("quest/questdetails", "");
        now_reading("");
"""),
     ("""        set_widget_text(
            "quest/questdetails",
            wrap_to_widget("quest/questdetails", tl::core::strip_markup(chosen->details())));
""", """        const std::string details = tl::core::strip_markup(chosen->details());
        now_reading(details);
        std::string body = wrap_to_widget("quest/questdetails", details);
        const Node* text = find_node_by_widget("quest/questdetails");
        const Node* below = find_node_by_widget("quest/RewardGoldBox");
        if (text != nullptr && below != nullptr && below->top > text->top) {
            std::vector<std::string> lines(1);
            for (const char c : body) {
                if (c == '\\n') lines.emplace_back();
                else lines.back() += c;
            }
            const float line =
                text->points * ui_points_to_pixels() * scale_ / static_cast<float>(height_ > 0 ? height_ : 1);
            const int shown = read_scroll_.fit(static_cast<int>(lines.size()),
                                               static_cast<int>((below->top - text->top) / line) - 1);
            if (read_scroll_.most > 0) {
                body.clear();
                for (int i = 0; i < shown; ++i)
                    body += lines[static_cast<size_t>(read_scroll_.at + i)] + "\\n";
                body += read_scroll_.at < read_scroll_.most ? kScrollHint : kScrollHintEnd;
            }
        }
        set_widget_text("quest/questdetails", body);
"""))
edit("src/render/inventory_menu_skills.cpp",
     ("""        const float bottom = frame.top + frame.height;
        const Ogre::ColourValue base = text_node.colour;
        size_t used = 0;
        for (size_t row = 0; row < lines.size(); ++row) {
            const float y = text_node.top + static_cast<float>(row) * line;
""", """        const float bottom = frame.top + frame.height;
        const Ogre::ColourValue base = text_node.colour;
        size_t used = 0;
        // PORT: a description longer than its frame, from the line the right stick has brought to the top.
        size_t skipped = 0;
        if (rich.text_widget != "skills/SkillNameText") {
            const int rows = static_cast<int>((bottom - text_node.top + 0.0001f) / line);
            const int over = std::max(0, static_cast<int>(lines.size()) - std::max(1, rows));
            longest = std::max(longest, over);
            skipped = static_cast<size_t>(std::min(over, read_scroll_.at));
        }
        for (size_t row = 0; row + skipped < lines.size(); ++row) {
            const float y = text_node.top + static_cast<float>(row) * line;
"""),
     ("            for (const TextSpan& span : lines[row]) {\n                if (used == rich.pool->size()) {",
      "            for (const TextSpan& span : lines[row + skipped]) {\n                if (used == rich.pool->size()) {"),
     ("    for (RichText& rich : rich_texts_) {\n        if (rich.pool == nullptr) continue;\n        for (Ogre::TextAreaOverlayElement* area : *rich.pool) area->hide();\n",
      "    int longest = 0;\n    for (RichText& rich : rich_texts_) {\n        if (rich.pool == nullptr) continue;\n        for (Ogre::TextAreaOverlayElement* area : *rich.pool) area->hide();\n"),
     ("""                area->setPosition(text_node.left + span.x, y);
                area->show();
            }
        }
    }
}
""", """                area->setPosition(text_node.left + span.x, y);
                area->show();
            }
        }
    }
    if (shown) read_scroll_.most = longest;
}
"""),
     ("    set_widget_image(\"skills/CurrentActiveSkillIconImage\", def.icon);\n", "    now_reading(def.name);\n    set_widget_image(\"skills/CurrentActiveSkillIconImage\", def.icon);\n"))

edit("src/render/inventory_menu_skills.cpp",
     ("""        const float line = text_node.points * ui_points_to_pixels() * scale_ / down;
        const std::vector<std::vector<TextSpan>> lines =
            wrap_runs(font, tl::core::markup_runs(rich.text), text_node.width, line, across, down);
""", """        float line = text_node.points * ui_points_to_pixels() * scale_ / down;
        std::vector<std::vector<TextSpan>> lines =
            wrap_runs(font, tl::core::markup_runs(rich.text), text_node.width, line, across, down);
        // PORT: a skill's name is made to fit its line or two; what followed the first was lost.
        if (rich.text_widget == "skills/SkillNameText") {
            for (const float least = line * 0.55f;
                 line > least && static_cast<float>(lines.size()) * line > frame.height + 0.0001f;) {
                line *= 0.95f;
                lines = wrap_runs(font, tl::core::markup_runs(rich.text), text_node.width, line, across,
                                  down);
            }
        }
"""))

# 6. What is said in a scene (the box at the foot of the screen, which grows with its text).
s = (root / "src/render/hud.cpp").read_text(encoding="utf-8")
if "scene_line_height" not in s:
    head = "constexpr float kLineHeight = 0.030f;\n"
    if s.count(head) != 1: sys.exit("hud.cpp: kLineHeight")
    at = s.index("constexpr float kFloatyHeight"); s = s[:at] + "/// PORT: a scene's lines, at the reading size.\nfloat scene_line_height() { return kLineHeight * ui_reading_scale(); }\n" + s[at:]
    for a in ('text("tl/hud/speaker", kLineHeight,', 'text("tl/hud/line", kLineHeight,', "set_char_height(speaker_, kLineHeight", "set_char_height(line_, kLineHeight",
              "const float padding = kLineHeight", "const float head_tall = kLineHeight", "text_left - 0.015f, kLineHeight)", "const float text_height = kLineHeight", "padding + kLineHeight"):
        if s.count(a) != 1: sys.exit("hud.cpp: " + a)
        s = s.replace(a, a.replace("kLineHeight", "scene_line_height()"))
    (root / "src/render/hud.cpp").write_text(s, encoding="utf-8")
print("text: larger where it is read, scrolled where it does not fit")
