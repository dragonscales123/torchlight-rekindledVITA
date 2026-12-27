// PS Vita input. The face buttons follow the Xbox pad by position (Cross = A, Circle = B,
// Square = X, Triangle = Y). The Vita has no second triggers or stick clicks, so the front
// screen stands in for them:
//   top left     L2 (skill)          top right     R2 (skill)
//   bottom right R3 (map)            bottom left   L3 (frame rate)
// The Ext2 read also gives the real L2/R2/L3/R3 of a pad on a PS TV.
#include "core/input.h"

#include "core/gamepad.h"

#include "core/log.h"

#include <psp2/common_dialog.h>
#include <psp2/ctrl.h>
#include <psp2/ime_dialog.h>
#include <psp2/kernel/threadmgr.h>
#include <psp2/touch.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iterator>
#include <string>

extern "C" void tl_vita_gl_dialog_frame(void);  // ogre-vita/tl_vita_gl.c

namespace tl::core {

namespace {

// 0..255 with 128 at rest, to the 360 pad's signed range, up positive for the vertical axis.
std::int16_t axis(unsigned char raw, bool flip) {
    int v = (static_cast<int>(raw) - 128) * 256;
    if (flip) v = -v;
    return static_cast<std::int16_t>(std::clamp(v, -32767, 32767));
}

struct Corners {
    bool top_left = false, top_right = false, bottom_left = false, bottom_right = false;
};

Corners touched_corners() {
    constexpr int kWidth = 1920, kHeight = 1088;  // the panel's own units
    constexpr int kX = kWidth / 4, kY = kHeight / 3;
    Corners c;
    SceTouchData touch{};
    if (sceTouchPeek(SCE_TOUCH_PORT_FRONT, &touch, 1) < 0) return c;
    for (unsigned i = 0; i < touch.reportNum; ++i) {
        const int x = touch.report[i].x, y = touch.report[i].y;
        const bool left = x < kX, right = x >= kWidth - kX;
        const bool top = y < kY, bottom = y >= kHeight - kY;
        c.top_left |= left && top;
        c.top_right |= right && top;
        c.bottom_left |= left && bottom;
        c.bottom_right |= right && bottom;
    }
    return c;
}

constexpr unsigned kMaxTyped = 128;

// UTF-8 to the keyboard's UTF-16, at most `limit` units and a terminator.
void to_utf16(const std::string& text, SceWChar16* out, unsigned limit) {
    unsigned n = 0;
    for (size_t i = 0; i < text.size() && n < limit;) {
        const unsigned char lead = static_cast<unsigned char>(text[i++]);
        unsigned code = lead;
        int more = 0;
        if (lead >= 0xF0) code = lead & 0x07u, more = 3;
        else if (lead >= 0xE0) code = lead & 0x0Fu, more = 2;
        else if (lead >= 0xC0) code = lead & 0x1Fu, more = 1;
        while (more-- > 0 && i < text.size())
            code = (code << 6) | (static_cast<unsigned char>(text[i++]) & 0x3Fu);
        if (code > 0xFFFF) code = '?';
        out[n++] = static_cast<SceWChar16>(code);
    }
    out[n] = 0;
}

std::string to_utf8(const SceWChar16* text) {
    std::string out;
    for (; *text != 0; ++text) {
        const unsigned c = *text;
        if (c >= 0xD800 && c < 0xE000) continue;  // halves of what no font here draws
        if (c < 0x80) {
            out += static_cast<char>(c);
        } else if (c < 0x800) {
            out += static_cast<char>(0xC0 | (c >> 6));
            out += static_cast<char>(0x80 | (c & 0x3F));
        } else {
            out += static_cast<char>(0xE0 | (c >> 12));
            out += static_cast<char>(0x80 | ((c >> 6) & 0x3F));
            out += static_cast<char>(0x80 | (c & 0x3F));
        }
    }
    return out;
}

}  // namespace

InputState poll_platform_input() {
    static bool ready = false;
    if (!ready) {
        sceCtrlSetSamplingModeExt(SCE_CTRL_MODE_ANALOG_WIDE);
        sceTouchSetSamplingState(SCE_TOUCH_PORT_FRONT, SCE_TOUCH_SAMPLING_STATE_START);
        ready = true;
    }
    InputState in;
    SceCtrlData pad{};
    if (sceCtrlPeekBufferPositiveExt2(0, &pad, 1) < 0) return in;
    const Corners corner = touched_corners();
    const unsigned held = pad.buttons;
    const auto down = [held](unsigned button) { return (held & button) != 0; };

    std::int16_t raw_x = axis(pad.lx, false), raw_y = axis(pad.ly, true);
    filter_stick(raw_x, raw_y, kLeftStickDeadzone);
    float x = static_cast<float>(raw_x) / kStickMax, y = static_cast<float>(raw_y) / kStickMax;
    in.stick_x = x;
    in.stick_y = y;
    if (down(SCE_CTRL_LEFT)) x -= 1.0f, in.dpad_x -= 1.0f;
    if (down(SCE_CTRL_RIGHT)) x += 1.0f, in.dpad_x += 1.0f;
    if (down(SCE_CTRL_DOWN)) y -= 1.0f;
    if (down(SCE_CTRL_UP)) y += 1.0f;
    const float length = std::sqrt(x * x + y * y);
    if (length > 1.0f) x /= length, y /= length;
    in.move_x = x;
    in.move_y = y;

    std::int16_t look_x = axis(pad.rx, false), look_y = axis(pad.ry, true);
    filter_stick(look_x, look_y, kRightStickDeadzone);
    in.look_x = static_cast<float>(look_x) / kStickMax;
    in.zoom = static_cast<float>(look_y) / kStickMax;

    in.confirm = down(SCE_CTRL_CROSS);
    in.skip = down(SCE_CTRL_CIRCLE);
    in.attack = down(SCE_CTRL_SQUARE);
    in.action_y = down(SCE_CTRL_TRIANGLE);
    in.quit = down(SCE_CTRL_START);
    in.inventory = down(SCE_CTRL_SELECT);
    // Under Ext2 the Vita's own shoulders read as L1/R1.
    in.tab_prev = down(SCE_CTRL_L1);
    in.tab_next = down(SCE_CTRL_R1);
    in.menu_prev = down(SCE_CTRL_L2) || corner.top_left;
    in.menu_next = down(SCE_CTRL_R2) || corner.top_right;
    in.map_toggle = down(SCE_CTRL_R3) || corner.bottom_right;
    in.fps_toggle = down(SCE_CTRL_L3) || corner.bottom_left;
    in.pet_stance = in.dpad_up = down(SCE_CTRL_UP);
    in.pet_town = in.dpad_down = down(SCE_CTRL_DOWN);
    in.dpad_left = down(SCE_CTRL_LEFT);
    in.dpad_right = down(SCE_CTRL_RIGHT);
    return in;
}

// The system keyboard, drawn by the renderer's swap (ogre-vita/tl_vita_gl.c) until it is closed.
bool text_entry(const std::string& title, const std::string& guide, std::string& text,
                unsigned max_chars) {
    (void)guide;
    if (take_scripted_text(text)) return true;

    // The dialog keeps pointers to these while it is up.
    static SceWChar16 wide_title[SCE_IME_DIALOG_MAX_TITLE_LENGTH + 1];
    static SceWChar16 initial[kMaxTyped + 1];
    static SceWChar16 typed[kMaxTyped + 1];
    const unsigned limit = std::min(max_chars, kMaxTyped);
    to_utf16(title, wide_title, SCE_IME_DIALOG_MAX_TITLE_LENGTH);
    to_utf16(text, initial, limit);
    std::fill(std::begin(typed), std::end(typed), SceWChar16{0});

    SceImeDialogParam param;
    sceImeDialogParamInit(&param);
    param.supportedLanguages = 0;  // the user's own
    param.languagesForced = SCE_FALSE;
    param.type = SCE_IME_TYPE_DEFAULT;
    param.dialogMode = SCE_IME_DIALOG_DIALOG_MODE_WITH_CANCEL;
    param.textBoxMode = SCE_IME_DIALOG_TEXTBOX_MODE_WITH_CLEAR;
    param.title = wide_title;
    param.maxTextLength = limit;
    param.initialText = initial;
    param.inputTextBuffer = typed;
    const int opened = sceImeDialogInit(&param);
    if (opened < 0) {
        TL_LOG_WARN("keyboard: sceImeDialogInit failed (0x%x)", static_cast<unsigned>(opened));
        return false;
    }
    while (sceImeDialogGetStatus() == SCE_COMMON_DIALOG_STATUS_RUNNING) tl_vita_gl_dialog_frame();
    SceImeDialogResult result{};
    sceImeDialogGetResult(&result);
    sceImeDialogTerm();
    // The button that closed it is still down, and would press what is under it.
    for (int i = 0; i < 120; ++i) {
        SceCtrlData pad{};
        sceCtrlPeekBufferPositiveExt2(0, &pad, 1);
        if (pad.buttons == 0) break;
        sceKernelDelayThread(16000);
    }
    TL_LOG_INFO("keyboard: closed, result %d, button %d", static_cast<int>(result.result),
                static_cast<int>(result.button));
    if (result.button != SCE_IME_DIALOG_BUTTON_ENTER) return false;
    text = to_utf8(typed);
    return true;
}

bool typing_in_window() { return false; }
std::string take_platform_typed_text() { return {}; }

}  // namespace tl::core
