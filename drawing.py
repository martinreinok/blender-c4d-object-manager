# SPDX-License-Identifier: GPL-3.0-or-later
"""Drawing of the Object Manager inside its Text Editor area (gpu + blf)."""

import math
import traceback

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader

from . import layout as L
from . import model
from .prefs import get_prefs

_handle = None
_error_reported = False


# --------------------------------------------------------------------------------------
# Painter: collects geometry so that everything is drawn in a few batches
# --------------------------------------------------------------------------------------

class Painter:
    def __init__(self):
        self.tri_pos = []
        self.tri_col = []
        self.lines = {}  # width -> (pos, col)

    # filled shapes ------------------------------------------------------------------
    def tri(self, a, b, c, col):
        self.tri_pos.extend(((a[0], a[1], 0.0), (b[0], b[1], 0.0), (c[0], c[1], 0.0)))
        self.tri_col.extend((col, col, col))

    def quad(self, a, b, c, d, col):
        self.tri(a, b, c, col)
        self.tri(a, c, d, col)

    def rect(self, x0, y0, x1, y1, col):
        self.quad((x0, y0), (x1, y0), (x1, y1), (x0, y1), col)

    def circle(self, cx, cy, r, col, seg=16):
        prev = (cx + r, cy)
        for i in range(1, seg + 1):
            a = 2.0 * math.pi * i / seg
            cur = (cx + r * math.cos(a), cy + r * math.sin(a))
            self.tri((cx, cy), prev, cur, col)
            prev = cur

    def round_rect(self, x0, y0, x1, y1, r, col, seg=4):
        r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
        self.rect(x0 + r, y0, x1 - r, y1, col)
        self.rect(x0, y0 + r, x0 + r, y1 - r, col)
        self.rect(x1 - r, y0 + r, x1, y1 - r, col)
        for cx, cy, a0 in ((x1 - r, y1 - r, 0.0), (x0 + r, y1 - r, 0.5 * math.pi),
                           (x0 + r, y0 + r, math.pi), (x1 - r, y0 + r, 1.5 * math.pi)):
            prev = (cx + r * math.cos(a0), cy + r * math.sin(a0))
            for i in range(1, seg + 1):
                a = a0 + 0.5 * math.pi * i / seg
                cur = (cx + r * math.cos(a), cy + r * math.sin(a))
                self.tri((cx, cy), prev, cur, col)
                prev = cur

    # lines --------------------------------------------------------------------------
    def line(self, a, b, col, width=1.0):
        pos, cols = self.lines.setdefault(round(width, 2), ([], []))
        pos.extend(((a[0], a[1], 0.0), (b[0], b[1], 0.0)))
        cols.extend((col, col))

    def polyline(self, pts, col, width=1.0, closed=False):
        for i in range(len(pts) - 1):
            self.line(pts[i], pts[i + 1], col, width)
        if closed and len(pts) > 2:
            self.line(pts[-1], pts[0], col, width)

    def circle_outline(self, cx, cy, r, col, width=1.0, seg=16):
        pts = [(cx + r * math.cos(2 * math.pi * i / seg), cy + r * math.sin(2 * math.pi * i / seg))
               for i in range(seg)]
        self.polyline(pts, col, width, closed=True)

    def rect_outline(self, x0, y0, x1, y1, col, width=1.0):
        self.polyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], col, width, closed=True)

    # flush --------------------------------------------------------------------------
    def flush(self, viewport):
        if self.tri_pos:
            shader = gpu.shader.from_builtin('SMOOTH_COLOR')
            batch = batch_for_shader(shader, 'TRIS', {"pos": self.tri_pos, "color": self.tri_col})
            batch.draw(shader)
        if self.lines:
            shader = gpu.shader.from_builtin('POLYLINE_SMOOTH_COLOR')
            shader.bind()
            shader.uniform_float("viewportSize", viewport)
            for width, (pos, cols) in self.lines.items():
                shader.uniform_float("lineWidth", width)
                batch = batch_for_shader(shader, 'LINES', {"pos": pos, "color": cols})
                batch.draw(shader)
        self.tri_pos, self.tri_col, self.lines = [], [], {}


# --------------------------------------------------------------------------------------
# Colours
# --------------------------------------------------------------------------------------

def rgba(c, a=1.0):
    c = tuple(c)
    if len(c) >= 4:
        return (c[0], c[1], c[2], c[3] * a)
    return (c[0], c[1], c[2], a)


def mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(len(a)))


def shade(c, f):
    return (min(1.0, c[0] * f), min(1.0, c[1] * f), min(1.0, c[2] * f), c[3] if len(c) > 3 else 1.0)


class Colors:
    def __init__(self, context):
        th = context.preferences.themes[0]
        ol = th.outliner
        self.back = rgba(ol.space.back)
        self.text = rgba(ol.space.text)
        self.text_hi = rgba(ol.space.text_hi)
        self.row_alt = rgba(ol.row_alternate)
        self.sel_row = rgba(ol.selected_highlight, 0.65)
        self.act_row = rgba(ol.active, 0.85)
        self.sel_text = rgba(ol.selected_object)
        self.act_text = rgba(ol.active_object)
        lum = sum(self.back[:3]) / 3.0
        self.dark_theme = lum < 0.5
        fg = (1.0, 1.0, 1.0) if self.dark_theme else (0.0, 0.0, 0.0)
        self.hover_row = (fg[0], fg[1], fg[2], 0.05)
        self.lines = (fg[0], fg[1], fg[2], 0.2)
        self.sep = (fg[0], fg[1], fg[2], 0.10)
        self.dim = (self.text[0], self.text[1], self.text[2], 0.45)
        self.arrow = (self.text[0], self.text[1], self.text[2], 0.75)
        self.accent = (1.0, 0.62, 0.15, 1.0)            # drop feedback (C4D orange)
        self.invalid = (0.95, 0.25, 0.2, 1.0)
        self.dot_default = (0.50, 0.50, 0.50, 1.0) if self.dark_theme else (0.62, 0.62, 0.62, 1.0)
        self.dot_on = (0.30, 0.85, 0.30, 1.0)
        self.dot_off = (0.95, 0.27, 0.22, 1.0)
        self.check_on = (0.35, 0.85, 0.35, 1.0)
        self.check_off = (0.95, 0.30, 0.25, 1.0)


# --------------------------------------------------------------------------------------
# Icons (drawn as vector glyphs, C4D-ish colours)
# --------------------------------------------------------------------------------------

COL_MESH = (0.35, 0.62, 0.98, 1.0)       # polygon objects / primitives: blue
COL_GENERATOR = (0.40, 0.80, 0.38, 1.0)  # objects with modifiers: green (C4D generators)
COL_NULL = (0.85, 0.85, 0.85, 1.0)
COL_LIGHT = (1.00, 0.82, 0.25, 1.0)
COL_CAMERA = (0.70, 0.74, 0.82, 1.0)
COL_SPLINE = (0.40, 0.82, 0.90, 1.0)
COL_BONE = (0.90, 0.86, 0.70, 1.0)
COL_PENCIL = (0.95, 0.62, 0.32, 1.0)
COL_LATTICE = (0.72, 0.52, 0.92, 1.0)
COL_OTHER = (0.62, 0.62, 0.66, 1.0)
COL_INSTANCE = (1.00, 0.60, 0.25, 1.0)


def draw_icon(P, otype, x, y, s, generator=False, instance=False, alpha=1.0):
    """Draw an object-type glyph in the square (x, y, s)."""

    def c(col, f=1.0):
        return (min(1.0, col[0] * f), min(1.0, col[1] * f), min(1.0, col[2] * f), col[3] * alpha)

    def p(u, v):
        return (x + u * s, y + v * s)

    w = max(1.0, s / 12.0)
    if otype == 'MESH':
        base = COL_GENERATOR if generator else COL_MESH
        top, ul, ur, ctr = p(0.5, 0.96), p(0.08, 0.73), p(0.92, 0.73), p(0.5, 0.50)
        ll, lr, bot = p(0.08, 0.27), p(0.92, 0.27), p(0.5, 0.04)
        P.quad(top, ur, ctr, ul, c(mix(base, (1, 1, 1, 1), 0.35)))
        P.quad(ul, ctr, bot, ll, c(base))
        P.quad(ctr, ur, lr, bot, c(base, 0.72))
        P.polyline([top, ur, lr, bot, ll, ul], c(base, 0.55), w * 0.8, closed=True)
    elif otype == 'EMPTY':
        if instance:
            P.round_rect(*p(0.1, 0.1), *p(0.9, 0.9), s * 0.12, c(COL_INSTANCE, 0.8))
            P.rect(*p(0.32, 0.32), *p(0.68, 0.68), c(COL_INSTANCE, 1.25))
        else:
            P.circle_outline(*p(0.5, 0.5), s * 0.22, c(COL_NULL), w * 1.4)
            P.line(p(0.5, 0.04), p(0.5, 0.28), c(COL_NULL), w * 1.4)
            P.line(p(0.5, 0.72), p(0.5, 0.96), c(COL_NULL), w * 1.4)
            P.line(p(0.04, 0.5), p(0.28, 0.5), c(COL_NULL), w * 1.4)
            P.line(p(0.72, 0.5), p(0.96, 0.5), c(COL_NULL), w * 1.4)
    elif otype == 'LIGHT':
        P.circle(*p(0.5, 0.5), s * 0.24, c(COL_LIGHT), seg=14)
        for i in range(8):
            a = i * math.pi / 4
            P.line(p(0.5 + 0.33 * math.cos(a), 0.5 + 0.33 * math.sin(a)),
                   p(0.5 + 0.47 * math.cos(a), 0.5 + 0.47 * math.sin(a)), c(COL_LIGHT), w * 1.3)
    elif otype == 'CAMERA':
        P.round_rect(*p(0.04, 0.24), *p(0.66, 0.76), s * 0.08, c(COL_CAMERA))
        P.tri(p(0.62, 0.5), p(0.96, 0.80), p(0.96, 0.20), c(COL_CAMERA, 0.8))
        P.circle(*p(0.35, 0.5), s * 0.11, c(COL_CAMERA, 0.55), seg=10)
    elif otype in {'CURVE', 'SURFACE'}:
        pts = [p(0.06 + 0.88 * t, 0.5 + 0.32 * math.sin(t * math.pi * 2.0)) for t in
               [i / 10.0 for i in range(11)]]
        P.polyline(pts, c(COL_GENERATOR if generator else COL_SPLINE), w * 1.6)
        P.circle(*pts[0], s * 0.09, c(COL_SPLINE), seg=8)
        P.circle(*pts[-1], s * 0.09, c(COL_SPLINE), seg=8)
    elif otype == 'FONT':
        col = c(COL_GENERATOR if generator else COL_SPLINE)
        P.rect(*p(0.12, 0.78), *p(0.88, 0.94), col)
        P.rect(*p(0.42, 0.06), *p(0.58, 0.80), col)
    elif otype == 'ARMATURE':
        P.quad(p(0.2, 0.2), p(0.42, 0.62), p(0.8, 0.8), p(0.62, 0.42), c(COL_BONE))
        P.circle(*p(0.2, 0.2), s * 0.14, c(COL_BONE, 0.85), seg=10)
        P.circle(*p(0.8, 0.8), s * 0.10, c(COL_BONE, 0.85), seg=10)
    elif otype in {'GREASEPENCIL', 'GPENCIL', 'GREASEPENCIL_V3'}:
        P.quad(p(0.22, 0.36), p(0.64, 0.78), p(0.78, 0.64), p(0.36, 0.22), c(COL_PENCIL))
        P.tri(p(0.22, 0.36), p(0.36, 0.22), p(0.08, 0.08), c(COL_PENCIL, 0.7))
    elif otype == 'LATTICE':
        for t in (0.15, 0.5, 0.85):
            P.line(p(t, 0.1), p(t, 0.9), c(COL_LATTICE), w * 1.2)
            P.line(p(0.1, t), p(0.9, t), c(COL_LATTICE), w * 1.2)
    elif otype == 'META':
        P.circle(*p(0.38, 0.42), s * 0.26, c(COL_SPLINE), seg=14)
        P.circle(*p(0.66, 0.62), s * 0.2, c(COL_SPLINE, 0.85), seg=14)
    elif otype == 'VOLUME':
        P.circle(*p(0.32, 0.42), s * 0.2, c(COL_OTHER), seg=12)
        P.circle(*p(0.58, 0.56), s * 0.26, c(COL_OTHER, 1.1), seg=12)
        P.circle(*p(0.74, 0.38), s * 0.18, c(COL_OTHER, 0.9), seg=12)
    elif otype == 'POINTCLOUD':
        for u, v in ((0.2, 0.3), (0.5, 0.2), (0.8, 0.35), (0.35, 0.65), (0.7, 0.72), (0.5, 0.48)):
            P.circle(*p(u, v), s * 0.09, c(COL_SPLINE), seg=8)
    elif otype == 'CURVES':
        for off in (0.2, 0.5, 0.8):
            pts = [p(off + 0.08 * math.sin(t * 6), 0.08 + 0.84 * t) for t in [i / 6 for i in range(7)]]
            P.polyline(pts, c(COL_PENCIL), w * 1.2)
    elif otype == 'SPEAKER':
        P.rect(*p(0.1, 0.35), *p(0.35, 0.65), c(COL_OTHER))
        P.quad(p(0.35, 0.35), p(0.7, 0.1), p(0.7, 0.9), p(0.35, 0.65), c(COL_OTHER, 0.85))
    elif otype == 'LIGHT_PROBE':
        P.circle_outline(*p(0.5, 0.5), s * 0.38, c(COL_LIGHT), w * 1.3)
        P.circle(*p(0.5, 0.5), s * 0.14, c(COL_LIGHT), seg=10)
    else:
        P.round_rect(*p(0.12, 0.12), *p(0.88, 0.88), s * 0.15, c(COL_OTHER))


def draw_arrow(P, x, y, s, expanded, col):
    cx, cy = x + s * 0.5, y + s * 0.5
    h = s * 0.26
    if expanded:
        P.tri((cx - h, cy + h * 0.55), (cx + h, cy + h * 0.55), (cx, cy - h * 0.75), col)
    else:
        P.tri((cx - h * 0.55, cy + h), (cx - h * 0.55, cy - h), (cx + h * 0.75, cy), col)


def draw_dot(P, cx, cy, r, col, ui):
    P.circle(cx, cy, r, col, seg=14)
    P.circle_outline(cx, cy, r, shade(col, 0.6), 1.0 * ui, seg=14)


# --------------------------------------------------------------------------------------
# Text
# --------------------------------------------------------------------------------------

FONT = 0


def text_size(context):
    try:
        points = context.preferences.ui_styles[0].widget.points
    except (AttributeError, IndexError):
        points = 11.0
    return points * context.preferences.system.ui_scale


def fit_text(text, width):
    if width <= 0:
        return ""
    if blf.dimensions(FONT, text)[0] <= width:
        return text
    ell = "…"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if blf.dimensions(FONT, text[:mid] + ell)[0] <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + ell if lo > 0 else ""


def draw_text(x, y, text, col, size):
    blf.size(FONT, size)
    blf.color(FONT, *col)
    blf.position(FONT, x, y, 0)
    blf.draw(FONT, text)


# --------------------------------------------------------------------------------------
# Main draw
# --------------------------------------------------------------------------------------

def draw_callback():
    global _error_reported
    context = bpy.context
    space = context.space_data
    if not model.is_om_space(space):
        return
    area, region = context.area, context.region
    if area is None or region is None:
        return
    try:
        draw_om(context, area, region)
        _error_reported = False
    except Exception:  # never let a drawing error spam the console every redraw
        if not _error_reported:
            traceback.print_exc()
            _error_reported = True


def draw_om(context, area, region):
    st = L.area_state(area)
    lay = L.compute(context, area, region)
    st.last = lay
    prefs = get_prefs()
    C = Colors(context)
    ui = lay.ui
    W, H, rh = lay.W, lay.H, lay.row_h
    fsize = text_size(context)
    tag_fsize = fsize * 0.72

    gpu.state.blend_set('ALPHA')
    P = Painter()
    texts = []  # (x, y, text, col, size)

    # Background covers the Text Editor underneath.
    P.rect(0, 0, W, H, C.back)

    blf.size(FONT, fsize)
    cap_h = blf.dimensions(FONT, "E")[1]
    hover = st.hover
    hover_row = hover.index if (hover is not None and hover.kind not in {'EMPTY', 'SPLITTER', 'SCROLLBAR'}) else -1
    overlay = st.overlay

    for i in range(lay.i0, lay.i1):
        row = lay.rows[i]
        d = row.deco
        y1 = L.row_top(lay, i)
        y0 = y1 - rh
        if i % 2 == 1:
            P.rect(0, y0, W, y1, C.row_alt)
        if d.active and d.selected:
            P.rect(0, y0, W, y1, C.act_row)
        elif d.selected:
            P.rect(0, y0, W, y1, C.sel_row)
        elif d.active:
            P.rect(0, y0, W, y1, rgba(C.act_row, 0.35))
        if i == hover_row and overlay is None:
            P.rect(0, y0, W, y1, C.hover_row)

        # Hierarchy lines.
        if prefs.show_tree_lines and row.depth > 0:
            for lvl in range(row.depth):
                lx = lay.pad + lvl * lay.indent + lay.arrow_w * 0.5
                P.line((lx, y0), (lx, y1), C.lines, 1.0 * ui)

        ax = L.row_x(lay, row)
        if row.has_children:
            draw_arrow(P, ax, y0 + (rh - lay.arrow_w) * 0.5, lay.arrow_w, row.expanded, C.arrow)

        alpha = 1.0 if d.in_layer else 0.45
        ix = ax + lay.arrow_w
        iy = y0 + (rh - lay.icon_w) * 0.5
        draw_icon(P, d.type, ix, iy, lay.icon_w, generator=d.is_generator,
                  instance=d.instance, alpha=alpha)

        # Name.
        nx = L.name_x(lay, row)
        if d.active:
            col = C.act_text if d.selected else C.text_hi
        elif d.selected:
            col = C.sel_text
        else:
            col = C.text
        if not d.in_layer:
            col = rgba(col, 0.45)
        blf.size(FONT, fsize)
        label = fit_text(row.name, lay.split_x - nx - lay.pad)
        texts.append((nx, y0 + (rh - cap_h) * 0.5, label, col, fsize))

        # Visibility dots (top: editor, bottom: render).
        dcx = lay.dots_x + lay.dots_w * 0.5
        r = 3.0 * ui
        for mode, dy in ((d.vis_editor, 0.27), (d.vis_render, -0.27)):
            dcol = (C.dot_default, C.dot_on, C.dot_off)[mode]
            draw_dot(P, dcx, y0 + rh * 0.5 + rh * dy * 0.8, r, dcol, ui)

        # Enable check (only for objects with modifiers, like C4D generators).
        if d.has_mods:
            cx0 = lay.check_x + lay.check_w * 0.5
            cy0 = y0 + rh * 0.5
            k = 4.0 * ui
            if d.mods_on:
                P.polyline([(cx0 - k, cy0), (cx0 - k * 0.3, cy0 - k * 0.8), (cx0 + k, cy0 + k * 0.9)],
                           C.check_on, 2.0 * ui)
            else:
                P.line((cx0 - k * 0.8, cy0 - k * 0.8), (cx0 + k * 0.8, cy0 + k * 0.8), C.check_off, 2.0 * ui)
                P.line((cx0 - k * 0.8, cy0 + k * 0.8), (cx0 + k * 0.8, cy0 - k * 0.8), C.check_off, 2.0 * ui)
        elif d.type == 'CAMERA':
            # Camera activation button (cameras can't have modifiers, so the column is free).
            hovered = (hover is not None and hover.kind == 'CHECK' and hover.index == i
                       and overlay is None)
            draw_camera_button(P, lay.check_x, y0, lay.check_w, rh, d.scene_camera, hovered, C, ui)

        # Tags.
        if lay.show_tags and d.tags:
            tx = lay.tags_x
            limit = W - (lay.sb_w + 2 if lay.has_scrollbar else 0)
            for t_i, tag in enumerate(d.tags):
                if tx + lay.tag_w > limit:
                    texts.append((tx, y0 + (rh - cap_h) * 0.5, "…", C.dim, fsize))
                    break
                draw_tag(P, texts, tag, tx, y0, lay, C, tag_fsize, ui,
                         hovered=(hover is not None and hover.kind == 'TAG'
                                  and hover.index == i and hover.sub == t_i))
                tx += lay.tag_w

    # Column separators.
    P.line((lay.split_x, 0), (lay.split_x, H), C.sep, 1.0 * ui)
    sep2 = lay.check_x + lay.check_w + lay.pad * 0.5
    P.line((sep2, 0), (sep2, H), C.sep, 1.0 * ui)

    # Scrollbar.
    if lay.has_scrollbar:
        frac_vis = H / max(1, lay.content_h)
        bar_h = max(20 * ui, H * frac_vis)
        t = lay.scroll / max(1, lay.max_scroll)
        by1 = H - (H - bar_h) * t
        bx = W - lay.sb_w - 1
        P.round_rect(bx, by1 - bar_h, bx + lay.sb_w, by1, lay.sb_w * 0.5,
                     (C.text[0], C.text[1], C.text[2], 0.25))

    if not lay.rows:
        msg = "No objects match the search" if lay.filter_text else "No objects — add some with Shift+A"
        blf.size(FONT, fsize)
        w = blf.dimensions(FONT, msg)[0]
        texts.append(((W - w) * 0.5, H - rh * 2, msg, C.dim, fsize))

    P.flush((W, H))
    for x, y, s, col, size in texts:
        draw_text(x, y, s, col, size)

    # Overlays (drag & drop, box select, tooltips).
    if overlay is not None:
        draw_overlay(context, lay, overlay, C, fsize, cap_h)
    elif hover is not None and hover.kind == 'TAG' and st.hover_xy is not None:
        tags = lay.rows[hover.index].deco.tags if 0 <= hover.index < len(lay.rows) else []
        if 0 <= hover.sub < len(tags):
            draw_tooltip(lay, st.hover_xy, tags[hover.sub].name, C, fsize, cap_h)
    elif hover is not None and hover.kind == 'CHECK' and st.hover_xy is not None:
        d = lay.rows[hover.index].deco if 0 <= hover.index < len(lay.rows) else None
        if d is not None and d.type == 'CAMERA':
            tip = "Active camera" if d.scene_camera else "Make this the active camera"
            draw_tooltip(lay, st.hover_xy, tip, C, fsize, cap_h)
    gpu.state.blend_set('NONE')


def draw_camera_button(P, x, y0, w, rh, active, hovered, C, ui):
    """C4D's camera activation icon: a viewfinder, bright when it is the scene camera."""
    cx, cy = x + w * 0.5, y0 + rh * 0.5
    k = min(w, rh) * 0.30
    if hovered:
        P.round_rect(x + 1, y0 + 1, x + w - 1, y0 + rh - 1, 3 * ui, (1, 1, 1, 0.12))
    if active:
        col = (1.0, 1.0, 1.0, 0.95) if C.dark_theme else (0.0, 0.0, 0.0, 0.9)
    else:
        col = (C.text[0], C.text[1], C.text[2], 0.35)
    lw = 1.5 * ui
    b = k * 0.55
    for sx, sy in ((-1, 1), (1, 1), (1, -1), (-1, -1)):
        corner = (cx + sx * k, cy + sy * k)
        P.line(corner, (corner[0] - sx * b, corner[1]), col, lw)
        P.line(corner, (corner[0], corner[1] - sy * b), col, lw)
    if active:
        P.circle(cx, cy, k * 0.38, col, seg=12)
    else:
        P.circle_outline(cx, cy, k * 0.38, col, 1.0 * ui, seg=12)


def draw_tag(P, texts, tag, x, y0, lay, C, tag_fsize, ui, hovered=False):
    rh = lay.row_h
    s = lay.tag_w - 4 * ui
    cx = x + lay.tag_w * 0.5
    cy = y0 + rh * 0.5
    a = 1.0 if tag.enabled else 0.35
    if hovered:
        P.round_rect(x + 1, y0 + 1, x + lay.tag_w - 1, y0 + rh - 1, 3 * ui, (1, 1, 1, 0.12))
    if tag.kind == 'MAT':
        r = s * 0.42
        base = (tag.color[0], tag.color[1], tag.color[2], a)
        P.circle(cx, cy, r, shade(base, 0.75), seg=18)
        P.circle(cx - r * 0.18, cy + r * 0.18, r * 0.72, base, seg=18)
        P.circle(cx - r * 0.38, cy + r * 0.38, r * 0.22, mix(base, (1, 1, 1, a), 0.6), seg=10)
        P.circle_outline(cx, cy, r, (0, 0, 0, 0.45 * a), 1.0 * ui, seg=18)
    else:
        half = s * 0.42
        col = (tag.color[0], tag.color[1], tag.color[2], a)
        P.round_rect(cx - half, cy - half, cx + half, cy + half, 3 * ui, col)
        blf.size(FONT, tag_fsize)
        tw, th = blf.dimensions(FONT, tag.label)[0], blf.dimensions(FONT, "E")[1]
        texts.append((cx - tw * 0.5, cy - th * 0.5, tag.label, (1, 1, 1, 0.95 * a), tag_fsize))


def draw_tooltip(lay, xy, text, C, fsize, cap_h):
    blf.size(FONT, fsize)
    w = blf.dimensions(FONT, text)[0]
    pad = 5 * lay.ui
    x = min(xy[0] + 12 * lay.ui, lay.W - w - 2 * pad - 2)
    x = max(2, x)
    y = xy[1] - 24 * lay.ui
    if y < 2:
        y = xy[1] + 14 * lay.ui
    P = Painter()
    P.round_rect(x, y, x + w + 2 * pad, y + cap_h + 2 * pad, 3 * lay.ui, (0.08, 0.08, 0.08, 0.92))
    P.flush((lay.W, lay.H))
    draw_text(x + pad, y + pad, text, (0.95, 0.95, 0.95, 1.0), fsize)


def draw_overlay(context, lay, ov, C, fsize, cap_h):
    P = Painter()
    ui = lay.ui
    rh = lay.row_h
    kind = ov.get("kind")
    if kind == 'DRAG':
        target = ov.get("target")
        col = C.accent if (target and target[2]) else C.invalid
        if target is not None:
            tkind, ti, _valid = target
            if tkind == 'ROOT_END':
                y = L.row_top(lay, len(lay.rows))
                x0 = lay.pad
                P.line((x0, y), (lay.split_x, y), col, 2.0 * ui)
                P.circle(x0, y, 3.0 * ui, col, seg=10)
            elif 0 <= ti < len(lay.rows):
                row = lay.rows[ti]
                y1 = L.row_top(lay, ti)
                y0 = y1 - rh
                if tkind == 'INTO':
                    x0 = L.row_x(lay, row) + lay.arrow_w - 2 * ui
                    P.round_rect(x0, y0 + 1, lay.split_x - 2, y1 - 1, 3 * ui, (col[0], col[1], col[2], 0.18))
                    P.rect_outline(x0, y0 + 1, lay.split_x - 2, y1 - 1, col, 1.5 * ui)
                else:
                    y = y1 if tkind == 'BEFORE' else y0
                    x0 = L.row_x(lay, row) + lay.arrow_w
                    P.line((x0, y), (lay.split_x, y), col, 2.0 * ui)
                    P.circle(x0, y, 3.0 * ui, col, seg=10)
        P.flush((lay.W, lay.H))
        # Label next to the cursor.
        mx, my = ov.get("mouse", (0, 0))
        label = ov.get("label", "")
        if ov.get("copy"):
            label = "+ " + label
        blf.size(FONT, fsize)
        w = blf.dimensions(FONT, label)[0]
        pad = 4 * ui
        x, y = mx + 14 * ui, my - 22 * ui
        P2 = Painter()
        P2.round_rect(x, y, x + w + 2 * pad, y + cap_h + 2 * pad, 3 * ui, (0.1, 0.1, 0.1, 0.85))
        P2.flush((lay.W, lay.H))
        draw_text(x + pad, y + pad, label, (1, 1, 1, 1), fsize)
    elif kind == 'BOX':
        x0, y0 = ov["start"]
        x1, y1 = ov["mouse"]
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        P.rect(x0, y0, x1, y1, (C.accent[0], C.accent[1], C.accent[2], 0.10))
        P.rect_outline(x0, y0, x1, y1, (C.accent[0], C.accent[1], C.accent[2], 0.8), 1.0 * ui)
        P.flush((lay.W, lay.H))


def register():
    global _handle
    _handle = bpy.types.SpaceTextEditor.draw_handler_add(draw_callback, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceTextEditor.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
