#!/usr/bin/env python3
"""The interface pack's button pictures as the Vita's: the four shapes, L and R, Select and Start, a corner of the screen for
what the pad's triggers and the map's stick click do. Only for a build that asks (TL_PAD=vita, which the Vita's build sets).
Safe to re-run.

usage: patch_buttons_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])

def edit(path, *pairs):
    p = root / path
    b = p.read_bytes(); crlf = b"\r\n" in b; s = o = b.decode("utf-8").replace("\r\n", "\n")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != o: p.write_bytes((s.replace("\n", "\r\n") if crlf else s).encode("utf-8"))

ART = '''

# --------------------------------------------------------------------------
# PORT: the PS Vita's own buttons (TL_PAD=vita).
# --------------------------------------------------------------------------

VITA = os.environ.get("TL_PAD") == "vita"
# The Xbox letter a button is asked for by: its place on the pad is the same.
VITA_COLOURS = {"A": (122, 170, 246), "B": (246, 98, 96), "X": (240, 140, 200), "Y": (84, 214, 160)}


def _vita_shape(w, h, letter, cx, cy, r, colour, width):
    """Cross, circle, square or triangle about (cx, cy)."""
    def mark(d, k, inset):
        line = max(1, round(width * k))
        if letter == "A":
            a = r * 0.78
            for sx in (-1, 1):
                d.line([((cx - sx * a) * k, (cy - a) * k), ((cx + sx * a) * k, (cy + a) * k)], fill=255, width=line)
        elif letter == "B":
            d.ellipse([(cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k], outline=255, width=line)
        elif letter == "X":
            a = r * 0.86
            d.rectangle([(cx - a) * k, (cy - a) * k, (cx + a) * k, (cy + a) * k], outline=255, width=line)
        else:
            a, up = r * 1.06, r * 0.14
            pts = [(cx, cy - a - up * 0.2), (cx + a * 0.98, cy + a * 0.72), (cx - a * 0.98, cy + a * 0.72)]
            pts = [(x * k, y * k) for x, y in pts]
            d.line(pts + pts[:2], fill=255, width=line, joint="curve")
    return _fill(_mask(w, h, lambda d, k: mark(d, k, 0)), colour + (255,), colour + (255,))


def vita_face_button(n, letter):
    def disc(d, k, inset):
        d.ellipse([(0.5 + inset) * k, (0.5 + inset) * k, (n - 0.5 - inset) * k,
                   (n - 0.5 - inset) * k], fill=255)

    body = _shape(n, n, disc, (74, 74, 82, 255), (20, 20, 25, 255), edge=(150, 146, 138, 255), rim=1.3, shine=0.28)
    return _stack(n, n, body, _vita_shape(n, n, letter, n / 2, n / 2, n * 0.265, VITA_COLOURS[letter], n * 0.115))


def vita_corner(w, h, right, bottom=False):
    """A touch on the screen's corner: the screen, that corner lit and a finger's ring on it."""
    sw, sh = w * 0.96, min(h * 0.8, w * 0.96 * 0.68)
    x0, y0 = (w - sw) / 2, (h - sh) / 2
    x1, y1 = x0 + sw, y0 + sh

    def screen(d, k, inset):
        d.rounded_rectangle([(x0 + inset) * k, (y0 + inset) * k, (x1 - inset) * k, (y1 - inset) * k],
                            radius=sh * 0.16 * k, fill=255)

    cx, cy = (x1 if right else x0), (y1 if bottom else y0)
    sx, sy = (-1 if right else 1), (-1 if bottom else 1)
    b = w * 0.07
    lit = _mask(w, h, lambda d, k: d.polygon([((cx + sx * b) * k, (cy + sy * b) * k),
                                               ((cx + sx * (b + sw * 0.5)) * k, (cy + sy * b) * k),
                                               ((cx + sx * b) * k, (cy + sy * (b + sh * 0.74)) * k)], fill=255))
    glass = _mask(w, h, lambda d, k: screen(d, k, w * 0.07))
    return _stack(w, h, _fill(_mask(w, h, lambda d, k: screen(d, k, 0)), IRON_LIGHT, IRON),
                  _fill(glass, (34, 38, 52, 255), (16, 18, 26, 255)),
                  _fill(ImageChops.multiply(lit, glass), (255, 222, 128, 255), BRASS))


def vita_select(w, h):
    out = _slab(w, h, h * 0.5, "", 0)
    a = h * 0.13
    return _stack(w, h, out, _fill(_mask(w, h, lambda d, k: d.rectangle(
        [(w / 2 - a * 1.9) * k, (h / 2 - a) * k, (w / 2 + a * 1.9) * k, (h / 2 + a) * k], fill=255)), INK, INK))


def vita_console(full_w, full_h):
    """The Vita, seen from the front: the Help screen's picture, clear of the words on either side."""
    w, h = round(full_w * 0.86), round(full_h * 0.86)
    k0 = w / 268.0

    def body(d, k, inset):
        s, i = k0 * k, inset / k0
        d.rounded_rectangle([(4 + i) * s, (44 + i) * s, (264 - i) * s, (152 - i) * s], radius=(52 - i) * s, fill=255)

    def shoulders(d, k, inset):
        s = k0 * k
        d.rounded_rectangle([26 * s, 38 * s, 84 * s, 60 * s], radius=9 * s, fill=255)
        d.rounded_rectangle([184 * s, 38 * s, 242 * s, 60 * s], radius=9 * s, fill=255)

    def rect(x0, y0, x1, y1, r):
        return _mask(w, h, lambda d, k: d.rounded_rectangle([v * k0 * k for v in (x0, y0, x1, y1)],
                                                            radius=r * k0 * k, fill=255))

    def disc(cx, cy, r):
        def draw(d, k, inset):
            i = min(inset, r * k0 * 0.45)
            d.ellipse([(cx - r) * k0 * k + i * k, (cy - r) * k0 * k + i * k,
                       (cx + r) * k0 * k - i * k, (cy + r) * k0 * k - i * k], fill=255)
        return draw

    layers = [_shape(w, h, shoulders, IRON, IRON_DARK, rim=0.12, shine=0.2),
              _shape(w, h, body, (78, 76, 80, 255), (30, 28, 32, 255), rim=0.2, shine=0.12),
              _fill(rect(62, 55, 206, 139, 3), IRON_EDGE, IRON_EDGE),
              _fill(rect(64, 57, 204, 137, 2), (40, 46, 66, 255), (18, 20, 30, 255))]
    for x, y, right, bottom in ((64, 57, 0, 0), (204, 57, 1, 0), (204, 137, 1, 1)):  # the corners that are touched
        sx, sy = (-1 if right else 1), (-1 if bottom else 1)
        layers.append(_fill(_mask(w, h, lambda d, k, x=x, y=y, sx=sx, sy=sy: d.polygon(
            [(x * k0 * k, y * k0 * k), ((x + sx * 30) * k0 * k, y * k0 * k), (x * k0 * k, (y + sy * 24) * k0 * k)],
            fill=255)), (255, 222, 128, 255), BRASS))
    for cx, cy in ((36, 114), (232, 114)):
        layers.append(_fill(_mask(w, h, lambda d, k, c=(cx, cy, 13): disc(*c)(d, k, 0)), IRON_EDGE, IRON_EDGE))
        layers.append(_shape(w, h, disc(cx, cy, 10), IRON, IRON_DARK, rim=0.1, shine=0.3))
    for cx, cy in ((224, 137), (238, 137)):  # Select and Start
        layers.append(_shape(w, h, disc(cx, cy, 3.5), IRON_LIGHT, IRON, rim=0.05))
    for (cx, cy), letter in zip(((232, 61), (247, 76), (217, 76), (232, 91)), "YBXA"):
        layers.append(_shape(w, h, disc(cx, cy, 7), (74, 74, 82, 255), (20, 20, 25, 255), rim=0.06))
        layers.append(_vita_shape(w, h, letter, cx * k0, cy * k0, 3.4 * k0, VITA_COLOURS[letter], 1.5 * k0))
    out = _stack(w, h, *layers)
    out.alpha_composite(dpad(round(32 * k0), ""), (round(20 * k0), round(62 * k0)))
    whole = Image.new("RGBA", (full_w, full_h), (0, 0, 0, 0))
    whole.alpha_composite(out, (round((full_w - w) * 0.42), round((full_h - h) / 2)))
    return whole


if VITA:
    face_button = vita_face_button
    controller = vita_console

    def bumper(w, h, label):  # noqa: F811
        return _slab(w, h, h * 0.42, label[0], h * 0.7)

    def trigger(w, h, label, right):  # noqa: F811
        return vita_corner(w, h, right)

    _pill = pill_button

    def pill_button(w, h, arrow):  # noqa: F811
        return vita_select(w, h) if arrow == "left" else _pill(w, h, arrow)
'''
p = root / "scripts/ui_pack_art.py"
s = p.read_text(encoding="utf-8")
if "PORT: the PS Vita's own buttons" in s: s = s[:s.index("\n\n# ----", s.index("def controller("))]
s = s.replace('"""\nfrom PIL import', '"""\nimport os\n\nfrom PIL import', 1) if "\nimport os\n" not in s else s
s = s.rstrip("\n") + "\n" + ART
if s != p.read_text(encoding="utf-8"): p.write_text(s, encoding="utf-8")

edit("scripts/ui_pack_front.py",
     ('        "analog_button_left_down": art.stick(38 * r, 37 * r, "L", "d"),\n',
      '        "analog_button_left_down": (art.vita_corner(38 * r, 37 * r, True, bottom=True) if art.VITA else\n'
      '                                    art.stick(38 * r, 37 * r, "L", "d")),\n'),
     ('"Zoom Camera",', '"Zoom, Turn Camera" if art.VITA else "Zoom Camera",'),
     ('HELP_TEXT = (\n', 'TRIGGERS = "the top corners of the screen" if art.VITA else "the triggers"\nHELP_TEXT = (\n'),
     ('    "Learn skills as you level up, map them to the triggers and face buttons, and swap "\n',
      '    f"Learn skills as you level up, map them to {TRIGGERS} and face buttons, and swap "\n'))
edit("cmake/ui_pack.cmake",
     ('        COMMAND "${TL_PYTHON}" "${CMAKE_SOURCE_DIR}/scripts/build_ui_pack.py" --out "${out_dir}"\n',
      '        COMMAND ${CMAKE_COMMAND} -E env "TL_PAD=$<$<BOOL:${VITA}>:vita>"\n'
      '                "${TL_PYTHON}" "${CMAKE_SOURCE_DIR}/scripts/build_ui_pack.py" --out "${out_dir}"\n'))
edit("src/core/tray_row.cpp",
     ('        row.requirement = "Press A to identify";\n',
      '#if defined(TL_PLATFORM_VITA)\n        row.requirement = "Press Cross to identify";\n#else\n'
      '        row.requirement = "Press A to identify";\n#endif\n'))
print("buttons: the Vita's")
