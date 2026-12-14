# SPDX-License-Identifier: GPL-3.0-or-later
"""Geometry of the Object Manager: rows, columns, hit testing and drop targets.

Coordinates are region pixels with the origin at the bottom-left, like Blender's.
Row ``i`` covers content heights ``[i * row_h, (i + 1) * row_h)`` measured from the top.
"""

import bpy

from . import model
from .prefs import get_prefs


class AreaState:
    """Per-area UI state that is not saved: scroll, column split, hover, drag feedback."""

    def __init__(self):
        self.scroll = 0.0
        self.right_w = None      # width of the columns right of the splitter (None = auto)
        self.hover = None        # Hit under the mouse
        self.hover_xy = None
        self.overlay = None      # dict describing drag / box-select feedback
        self.last = None         # Layout used by the last draw (for hover)


STATES = {}


def area_state(area):
    key = area.as_pointer()
    st = STATES.get(key)
    if st is None:
        st = STATES[key] = AreaState()
    return st


def clear_hover_everywhere(except_area=None):
    changed = False
    skip = except_area.as_pointer() if except_area is not None else None
    for key, st in STATES.items():
        if key != skip and st.hover is not None:
            st.hover = None
            st.hover_xy = None
            changed = True
    return changed


def any_hover():
    return any(st.hover is not None for st in STATES.values())


# --------------------------------------------------------------------------------------
# Tags
# --------------------------------------------------------------------------------------

MOD_GENERATE = {
    'ARRAY', 'BEVEL', 'BOOLEAN', 'BUILD', 'DECIMATE', 'EDGE_SPLIT', 'NODES', 'MASK',
    'MIRROR', 'MESH_TO_VOLUME', 'MULTIRES', 'REMESH', 'SCREW', 'SKIN', 'SOLIDIFY',
    'SUBSURF', 'TRIANGULATE', 'VOLUME_TO_MESH', 'WELD', 'WIREFRAME',
}
MOD_DEFORM = {
    'ARMATURE', 'CAST', 'CURVE', 'DISPLACE', 'HOOK', 'LAPLACIANDEFORM', 'LATTICE',
    'MESH_DEFORM', 'SHRINKWRAP', 'SIMPLE_DEFORM', 'SMOOTH', 'CORRECTIVE_SMOOTH',
    'LAPLACIANSMOOTH', 'SURFACE_DEFORM', 'WARP', 'WAVE', 'VOLUME_DISPLACE', 'GREASE_PENCIL_LATTICE',
}
MOD_PHYSICS = {
    'CLOTH', 'COLLISION', 'DYNAMIC_PAINT', 'EXPLODE', 'FLUID', 'OCEAN',
    'PARTICLE_INSTANCE', 'PARTICLE_SYSTEM', 'SOFT_BODY', 'SURFACE',
}
MOD_LETTER = {
    'SUBSURF': "S", 'MIRROR': "M", 'ARRAY': "A", 'BEVEL': "B", 'BOOLEAN': "Bo",
    'SOLIDIFY': "So", 'NODES': "G", 'ARMATURE': "Ar", 'SHRINKWRAP': "Sh",
    'TRIANGULATE': "T", 'WELD': "W", 'WIREFRAME': "Wi", 'DISPLACE': "D",
    'SIMPLE_DEFORM': "Sd", 'SMOOTH': "Sm", 'CORRECTIVE_SMOOTH': "Cs", 'DECIMATE': "De",
    'REMESH': "R", 'SCREW': "Sc", 'SKIN': "Sk", 'LATTICE': "L", 'CURVE': "C",
    'WAVE': "Wv", 'CLOTH': "Cl", 'PARTICLE_SYSTEM': "P", 'MULTIRES': "Mr",
    'WEIGHTED_NORMAL': "N", 'DATA_TRANSFER': "Dt", 'HOOK': "H", 'CAST': "Ca",
}

COL_GENERATE = (0.36, 0.72, 0.36)
COL_DEFORM = (0.62, 0.45, 0.85)
COL_PHYSICS = (0.90, 0.55, 0.25)
COL_EDIT = (0.35, 0.55, 0.85)
COL_CONSTRAINT = (0.30, 0.62, 0.70)


def modifier_color(mtype):
    if mtype in MOD_GENERATE:
        return COL_GENERATE
    if mtype in MOD_DEFORM:
        return COL_DEFORM
    if mtype in MOD_PHYSICS:
        return COL_PHYSICS
    return COL_EDIT


class Tag:
    __slots__ = ("kind", "index", "label", "color", "enabled", "name")

    def __init__(self, kind, index, label, color, enabled, name):
        self.kind = kind
        self.index = index
        self.label = label
        self.color = color
        self.enabled = enabled
        self.name = name


def object_tags(ob):
    tags = []
    for i, mod in enumerate(ob.modifiers):
        label = MOD_LETTER.get(mod.type, mod.type[:1].upper())
        tags.append(Tag('MOD', i, label, modifier_color(mod.type), mod.show_viewport,
                        "%s (%s)" % (mod.name, mod.bl_rna.name)))
    for i, con in enumerate(ob.constraints):
        tags.append(Tag('CON', i, "C", COL_CONSTRAINT, con.enabled, con.name))
    for i, slot in enumerate(ob.material_slots):
        mat = slot.material
        if mat is not None:
            tags.append(Tag('MAT', i, None, tuple(mat.diffuse_color)[:3], True, mat.name))
    return tags


# --------------------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------------------

class Deco:
    """Display data for one visible row."""

    __slots__ = ("selected", "active", "in_layer", "vis_editor", "vis_render",
                 "has_mods", "mods_on", "tags", "type", "is_generator", "instance",
                 "scene_camera")


class Layout:
    pass


def get_filter_text(context):
    settings = getattr(context.window_manager, "c4dom", None)
    return settings.filter_text if settings is not None else ""


def compute(context, area, region, decorate=True):
    st = area_state(area)
    prefs = get_prefs()
    ui = context.preferences.system.ui_scale

    lay = Layout()
    lay.ui = ui
    lay.W = region.width
    lay.H = region.height
    lay.row_h = max(8, round(prefs.row_height * ui))
    lay.indent = round(14 * ui)
    lay.arrow_w = round(14 * ui)
    lay.icon_w = round(16 * ui)
    lay.pad = round(4 * ui)
    lay.dots_w = round(14 * ui)
    lay.check_w = round(18 * ui)
    lay.tag_w = round(18 * ui)
    lay.sb_w = round(6 * ui)
    lay.show_tags = prefs.show_tags

    scene = context.scene
    view_layer = context.view_layer
    lay.scene = scene
    lay.view_layer = view_layer
    lay.tree = model.Tree(scene)
    lay.filter_text = get_filter_text(context)
    lay.rows = model.flatten(lay.tree, lay.filter_text)

    # Columns.
    min_right = lay.dots_w + lay.check_w + 3 * lay.pad
    auto_right = min_right + (3 * lay.tag_w if lay.show_tags else 0)
    right_w = st.right_w if st.right_w is not None else auto_right
    right_w = max(min_right, min(right_w, lay.W - round(90 * ui)))
    right_w = max(right_w, min_right)
    lay.split_x = lay.W - right_w
    lay.dots_x = lay.split_x + lay.pad
    lay.check_x = lay.dots_x + lay.dots_w
    lay.tags_x = lay.check_x + lay.check_w + lay.pad

    # Scrolling.
    lay.content_h = len(lay.rows) * lay.row_h
    lay.max_scroll = max(0, lay.content_h - lay.H + lay.row_h // 2)
    st.scroll = max(0.0, min(st.scroll, float(lay.max_scroll)))
    lay.scroll = st.scroll
    lay.has_scrollbar = lay.content_h > lay.H
    n = len(lay.rows)
    lay.i0 = max(0, int(lay.scroll // lay.row_h))
    lay.i1 = min(n, int((lay.scroll + lay.H) // lay.row_h) + 1)

    if decorate:
        decorate_rows(lay, context)
    return lay


def decorate_rows(lay, context):
    vl = lay.view_layer
    active = vl.objects.active
    scene_camera = lay.scene.camera
    tree = lay.tree
    for i in range(lay.i0, lay.i1):
        row = lay.rows[i]
        ob = row.obj
        d = Deco()
        try:
            d.selected = ob.select_get(view_layer=vl)
            d.in_layer = True
        except RuntimeError:
            d.selected = False
            d.in_layer = False
        d.active = ob == active
        parent = tree.parent_of.get(ob)
        pe = model.editor_hidden(parent, vl) if parent is not None else False
        pr = parent.hide_render if parent is not None else False
        d.vis_editor = model.shown_mode(ob.c4dom_vis_editor, pe, model.editor_hidden(ob, vl))
        d.vis_render = model.shown_mode(ob.c4dom_vis_render, pr, ob.hide_render)
        mods = ob.modifiers
        d.has_mods = len(mods) > 0
        d.mods_on = d.has_mods and any(m.show_viewport for m in mods)
        d.tags = object_tags(ob) if lay.show_tags else []
        d.type = ob.type
        d.is_generator = d.has_mods
        d.instance = ob.type == 'EMPTY' and ob.instance_type == 'COLLECTION' and ob.instance_collection is not None
        d.scene_camera = ob == scene_camera
        row.deco = d


def row_top(lay, i):
    return lay.H - i * lay.row_h + lay.scroll


def row_x(lay, row):
    """x of the fold arrow for ``row``."""
    return lay.pad + row.depth * lay.indent


def name_x(lay, row):
    return row_x(lay, row) + lay.arrow_w + lay.icon_w + lay.pad


# --------------------------------------------------------------------------------------
# Hit testing
# --------------------------------------------------------------------------------------

class Hit:
    __slots__ = ("kind", "index", "sub", "frac")

    def __init__(self, kind, index=-1, sub=-1, frac=0.0):
        self.kind = kind
        self.index = index
        self.sub = sub
        self.frac = frac

    def key(self):
        return (self.kind, self.index, self.sub)


def hit_test(lay, mx, my):
    if lay.has_scrollbar and mx >= lay.W - lay.sb_w - 2:
        return Hit('SCROLLBAR')
    if abs(mx - lay.split_x) <= max(3, round(3 * lay.ui)):
        return Hit('SPLITTER')
    cy = (lay.H - my) + lay.scroll
    if cy < 0:
        return Hit('EMPTY')
    i = int(cy // lay.row_h)
    if i >= len(lay.rows):
        return Hit('EMPTY', index=len(lay.rows))
    frac = (cy - i * lay.row_h) / lay.row_h
    row = lay.rows[i]
    if mx >= lay.split_x:
        if lay.dots_x <= mx < lay.dots_x + lay.dots_w:
            return Hit('DOT_EDITOR' if frac < 0.5 else 'DOT_RENDER', i, frac=frac)
        if lay.check_x <= mx < lay.check_x + lay.check_w:
            return Hit('CHECK', i, frac=frac)
        if lay.show_tags and mx >= lay.tags_x:
            t = int((mx - lay.tags_x) // lay.tag_w)
            tags = row.deco.tags if row.deco is not None else object_tags(row.obj)
            if 0 <= t < len(tags):
                return Hit('TAG', i, sub=t, frac=frac)
        return Hit('ROW_RIGHT', i, frac=frac)
    ax = row_x(lay, row)
    if row.has_children and ax - 2 <= mx < ax + lay.arrow_w:
        return Hit('ARROW', i, frac=frac)
    return Hit('ROW', i, frac=frac)


def row_index_at(lay, my):
    cy = (lay.H - my) + lay.scroll
    if cy < 0:
        return -1
    return int(cy // lay.row_h)


# --------------------------------------------------------------------------------------
# Drop targets
# --------------------------------------------------------------------------------------

def drop_target(lay, mx, my, dragged):
    """Return (kind, row_index, valid) for dropping ``dragged`` (a set) at the mouse.

    kind: 'INTO' (become first child), 'BEFORE', 'AFTER', 'ROOT_END' (unparent, last).
    """
    rows = lay.rows
    tree = lay.tree
    cy = (lay.H - my) + lay.scroll
    if not rows or cy >= len(rows) * lay.row_h:
        return ('ROOT_END', len(rows), True)
    if cy < 0:
        cy = 0
    i = int(cy // lay.row_h)
    frac = (cy - i * lay.row_h) / lay.row_h
    row = rows[i]
    ob = row.obj
    if frac < 0.25:
        kind = 'BEFORE'
    elif frac > 0.75:
        kind = 'INTO' if (row.expanded and row.has_children) else 'AFTER'
    else:
        kind = 'INTO'
    if kind == 'INTO':
        valid = not tree.is_inside(ob, dragged)
    else:
        parent = tree.parent_of.get(ob)
        valid = not tree.is_inside(parent, dragged) and ob not in dragged
    return (kind, i, valid)


def object_rows_visible(lay):
    return [row.obj for row in lay.rows]


def find_row(lay, ob):
    for i, row in enumerate(lay.rows):
        if row.obj == ob:
            return i
    return -1


def ensure_visible(lay, st, index):
    """Scroll so that row ``index`` is inside the region."""
    top = index * lay.row_h
    bottom = top + lay.row_h
    if top < st.scroll:
        st.scroll = float(top)
    elif bottom > st.scroll + lay.H:
        st.scroll = float(bottom - lay.H)
    st.scroll = max(0.0, st.scroll)


def tag_redraw_area(area):
    try:
        area.tag_redraw()
    except ReferenceError:
        pass


def forget_area_states():
    """Drop state of areas that no longer exist."""
    alive = set()
    wm = bpy.context.window_manager
    if wm is None:
        return
    for win in wm.windows:
        if win.screen is None:
            continue
        for area in win.screen.areas:
            alive.add(area.as_pointer())
    for key in list(STATES):
        if key not in alive:
            del STATES[key]
