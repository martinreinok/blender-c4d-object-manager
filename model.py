# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene model for the Object Manager: hierarchy, ordering, visibility, reparenting.

Blender has no object order and no inherited visibility, so both are stored on the
objects themselves in a few hidden properties:

* ``c4dom_order``       sort index among siblings (0 = never placed, sorted by name)
* ``c4dom_vis_editor``  0 = default (grey), 1 = on (green), 2 = off (red)
* ``c4dom_vis_render``  same for rendering
* ``c4dom_expanded``    fold state, written when the file is saved
"""

import re

import bpy
from bpy.props import BoolProperty, IntProperty
from mathutils import Matrix

OM_TEXT_NAME = ".Object Manager"

MODE_DEFAULT, MODE_ON, MODE_OFF = 0, 1, 2

# Expanded objects, by session_uid (survives undo, unlike ID properties).
EXPANDED = set()


# --------------------------------------------------------------------------------------
# Object Manager areas
# --------------------------------------------------------------------------------------

def is_om_space(space):
    try:
        return (
            space is not None
            and space.type == 'TEXT_EDITOR'
            and space.text is not None
            and space.text.name == OM_TEXT_NAME
        )
    except ReferenceError:
        return False


def om_text(create=True):
    text = bpy.data.texts.get(OM_TEXT_NAME)
    if text is None and create:
        text = bpy.data.texts.new(OM_TEXT_NAME)
        text.use_fake_user = True
    return text


def make_om_area(area):
    """Turn ``area`` into an Object Manager (a Text Editor showing the hidden OM text)."""
    area.type = 'TEXT_EDITOR'
    space = area.spaces.active
    space.text = om_text()
    space.show_line_numbers = False
    space.show_syntax_highlight = False
    space.show_word_wrap = False
    space.show_margin = False
    space.show_line_highlight = False
    space.show_region_footer = False
    space.show_region_ui = False
    area.tag_redraw()


def iter_om_areas():
    wm = bpy.context.window_manager
    if wm is None:
        return
    for win in wm.windows:
        screen = win.screen
        if screen is None:
            continue
        for area in screen.areas:
            if area.type == 'TEXT_EDITOR' and is_om_space(area.spaces.active):
                yield win, area


def redraw_om():
    for _win, area in iter_om_areas():
        area.tag_redraw()


def clean_om_text():
    """Text typed or dropped into the hidden text is invisible; keep the text empty anyway."""
    text = bpy.data.texts.get(OM_TEXT_NAME)
    if text is not None and text.library is None:
        if len(text.lines) > 1 or text.lines[0].body:
            text.clear()


# --------------------------------------------------------------------------------------
# Hierarchy
# --------------------------------------------------------------------------------------

_num_re = re.compile(r"(\d+)")


def natural_key(name):
    return [int(t) if t.isdigit() else t for t in _num_re.split(name.lower())]


def sort_key(ob):
    return (ob.c4dom_order, natural_key(ob.name))


class Tree:
    """Parent/child maps for the objects of one scene.  Roots are under ``None``."""

    __slots__ = ("children", "parent_of")

    def __init__(self, scene):
        objects = list(scene.objects)
        in_scene = set(objects)
        children = {None: []}
        parent_of = {}
        for ob in objects:
            parent = ob.parent
            if parent is not None and parent not in in_scene:
                parent = None
            parent_of[ob] = parent
            children.setdefault(parent, []).append(ob)
        for lst in children.values():
            lst.sort(key=sort_key)
        self.children = children
        self.parent_of = parent_of

    def kids(self, ob):
        return self.children.get(ob, ())

    def descendants(self, ob):
        out = []
        stack = list(reversed(self.kids(ob)))
        while stack:
            o = stack.pop()
            out.append(o)
            stack.extend(reversed(self.kids(o)))
        return out

    def is_inside(self, ob, group):
        """True if ``ob`` is in ``group`` or below one of its objects."""
        while ob is not None:
            if ob in group:
                return True
            ob = self.parent_of.get(ob)
        return False

    def ancestors(self, ob):
        out = []
        ob = self.parent_of.get(ob)
        while ob is not None:
            out.append(ob)
            ob = self.parent_of.get(ob)
        return out

    def dfs(self):
        out = []
        stack = list(reversed(self.children[None]))
        while stack:
            o = stack.pop()
            out.append(o)
            stack.extend(reversed(self.kids(o)))
        return out

    def top_level(self, objs):
        """``objs`` without the ones that sit below another one, in display order."""
        group = set(objs)
        tops = [o for o in objs if not self.is_inside(self.parent_of.get(o), group)]
        index = {o: i for i, o in enumerate(self.dfs())}
        tops.sort(key=lambda o: index.get(o, 0))
        return tops


class Row:
    __slots__ = ("obj", "name", "depth", "has_children", "expanded", "deco")

    def __init__(self, obj, depth, has_children, expanded):
        self.obj = obj
        self.name = obj.name
        self.depth = depth
        self.has_children = has_children
        self.expanded = expanded
        self.deco = None  # filled in for visible rows by the layout


def flatten(tree, filter_text=""):
    """Visible rows in display order."""
    rows = []
    show = None
    if filter_text:
        needle = filter_text.lower()
        show = set()
        for ob in tree.parent_of:
            if needle in ob.name.lower():
                while ob is not None and ob not in show:
                    show.add(ob)
                    ob = tree.parent_of.get(ob)
    stack = [(ob, 0) for ob in reversed(tree.children[None])]
    while stack:
        ob, depth = stack.pop()
        if show is not None and ob not in show:
            continue
        kids = tree.kids(ob)
        if show is not None:
            kids = [k for k in kids if k in show]
            expanded = bool(kids)
            has_children = bool(tree.kids(ob))
        else:
            expanded = bool(kids) and ob.session_uid in EXPANDED
            has_children = bool(kids)
        rows.append(Row(ob, depth, has_children, expanded))
        if expanded:
            stack.extend((k, depth + 1) for k in reversed(kids))
    return rows


def set_expanded(ob, state):
    if state:
        EXPANDED.add(ob.session_uid)
    else:
        EXPANDED.discard(ob.session_uid)


def is_expanded(ob):
    return ob.session_uid in EXPANDED


# --------------------------------------------------------------------------------------
# Ordering
# --------------------------------------------------------------------------------------

def _set_int(ob, attr, value):
    if getattr(ob, attr) != value:
        try:
            setattr(ob, attr, value)
        except (AttributeError, TypeError, RuntimeError):
            pass  # linked / non-editable data


def renumber(objs):
    for i, ob in enumerate(objs):
        _set_int(ob, "c4dom_order", i + 1)


class NewObjectWatcher:
    """Gives objects created after load an order index that puts them on top."""

    def __init__(self):
        self.known = set()
        self.count = -1
        self.paused = False

    def reset(self):
        self.known = {ob.session_uid for ob in bpy.data.objects}
        self.count = len(bpy.data.objects)

    def update(self, on_top):
        if self.paused:
            return
        objects = bpy.data.objects
        count = len(objects)
        if count == self.count:
            return
        self.count = count
        new = [ob for ob in objects if ob.session_uid not in self.known]
        if not new:
            return
        self.known.update(ob.session_uid for ob in new)
        if not on_top:
            return
        fresh = [ob for ob in new if ob.c4dom_order == 0 and ob.library is None]
        if not fresh:
            return
        lowest = min(0, min(ob.c4dom_order for ob in objects))
        fresh.sort(key=lambda o: natural_key(o.name))
        start = lowest - len(fresh)
        for i, ob in enumerate(fresh):
            _set_int(ob, "c4dom_order", start + i)


WATCHER = NewObjectWatcher()


# --------------------------------------------------------------------------------------
# Reparenting
# --------------------------------------------------------------------------------------

IDENTITY = Matrix.Identity(4)


def _parent_matrix(ob):
    """World matrix that ``ob``'s local transform is currently relative to."""
    if ob.parent is None:
        return IDENTITY.copy()
    if ob.parent_type == 'OBJECT':
        return ob.parent.matrix_world @ ob.matrix_parent_inverse
    # Bone / vertex parents: derive it from the evaluated result.
    return ob.matrix_world @ ob.matrix_basis.inverted_safe()


def reparent(ob, new_parent, new_parent_world=None):
    """Parent ``ob`` to ``new_parent`` keeping its world transform, C4D style.

    The parent inverse matrix is reset, so the object's Location/Rotation/Scale become
    relative to the new parent, as they are in Cinema 4D.
    """
    if ob.parent == new_parent:
        return False  # only reordered: leave the parenting untouched
    old = _parent_matrix(ob)
    if new_parent is None:
        new = IDENTITY.copy()
    else:
        new = new_parent_world if new_parent_world is not None else new_parent.matrix_world.copy()
    basis = new.inverted_safe() @ old @ ob.matrix_basis
    ob.parent = new_parent
    if new_parent is not None:
        ob.parent_type = 'OBJECT'
    ob.matrix_parent_inverse = IDENTITY
    ob.matrix_basis = basis
    return True


def move_objects(tree, objs, new_parent, index, new_parent_world=None):
    """Move ``objs`` (top-level, in order) under ``new_parent`` at sibling ``index``."""
    moving = set(objs)
    for ob in objs:
        reparent(ob, new_parent, new_parent_world)
    siblings = [s for s in tree.kids(new_parent) if s not in moving]
    index = max(0, min(index, len(siblings)))
    renumber(siblings[:index] + list(objs) + siblings[index:])


# --------------------------------------------------------------------------------------
# Visibility (C4D traffic lights with inheritance)
# --------------------------------------------------------------------------------------

def editor_hidden(ob, view_layer):
    try:
        hidden = ob.hide_get(view_layer=view_layer)
    except RuntimeError:
        hidden = False
    return hidden or ob.hide_viewport


def render_hidden(ob, _view_layer=None):
    return ob.hide_render


VIS = {
    'EDITOR': ("c4dom_vis_editor", editor_hidden),
    'RENDER': ("c4dom_vis_render", render_hidden),
}


def shown_mode(mode, parent_hidden, hidden):
    """Mode to display, given what Blender actually shows.

    If someone hid or showed the object outside the Object Manager (H key, Outliner eye),
    the dot shows the real state instead of the stored one.
    """
    predicted = mode == MODE_OFF or (mode == MODE_DEFAULT and parent_hidden)
    if predicted == hidden:
        return mode
    return MODE_OFF if hidden else MODE_ON


def adopt_visibility(tree, view_layer, which):
    """Store visibility changes made outside the Object Manager as explicit modes."""
    attr, getter = VIS[which]
    stack = [(ob, False) for ob in tree.children[None]]
    while stack:
        ob, parent_hidden = stack.pop()
        hidden = getter(ob, view_layer)
        mode = getattr(ob, attr)
        shown = shown_mode(mode, parent_hidden, hidden)
        if shown != mode:
            _set_int(ob, attr, MODE_DEFAULT if (shown == MODE_ON and not parent_hidden) else shown)
        stack.extend((k, hidden) for k in tree.kids(ob))


def apply_visibility(tree, view_layer, which):
    """Push the stored modes (with inheritance) to Blender's hide flags."""
    attr, getter = VIS[which]
    stack = [(ob, False) for ob in tree.children[None]]
    while stack:
        ob, parent_hidden = stack.pop()
        mode = getattr(ob, attr)
        hidden = mode == MODE_OFF or (mode == MODE_DEFAULT and parent_hidden)
        if getter(ob, view_layer) != hidden:
            try:
                if which == 'EDITOR':
                    if not hidden and ob.hide_viewport:
                        ob.hide_viewport = False
                    ob.hide_set(hidden, view_layer=view_layer)
                else:
                    ob.hide_render = hidden
            except (RuntimeError, AttributeError):
                pass
        stack.extend((k, hidden) for k in tree.kids(ob))


def adopt_all(tree, view_layer):
    adopt_visibility(tree, view_layer, 'EDITOR')
    adopt_visibility(tree, view_layer, 'RENDER')


def apply_all(tree, view_layer):
    apply_visibility(tree, view_layer, 'EDITOR')
    apply_visibility(tree, view_layer, 'RENDER')


def next_mode(mode):
    """C4D cycles grey -> green -> red -> grey."""
    return {MODE_DEFAULT: MODE_ON, MODE_ON: MODE_OFF, MODE_OFF: MODE_DEFAULT}[mode]


# --------------------------------------------------------------------------------------
# Selection
# --------------------------------------------------------------------------------------

def is_selected(ob, view_layer):
    try:
        return ob.select_get(view_layer=view_layer)
    except RuntimeError:
        return False


def set_selected(ob, state, view_layer):
    try:
        ob.select_set(state, view_layer=view_layer)
    except RuntimeError:
        pass


def set_active(view_layer, ob):
    try:
        view_layer.objects.active = ob
    except (RuntimeError, ValueError, TypeError):
        pass


def selected_objects(context, tree):
    return [ob for ob in context.selected_objects if ob in tree.parent_of]


def select_only(context, objs, active="KEEP"):
    vl = context.view_layer
    keep = set(objs)
    for ob in context.selected_objects:
        if ob not in keep:
            set_selected(ob, False, vl)
    for ob in objs:
        set_selected(ob, True, vl)
    if active != "KEEP":
        set_active(vl, active)


# --------------------------------------------------------------------------------------
# Properties registered on Object
# --------------------------------------------------------------------------------------

def register_props():
    bpy.types.Object.c4dom_order = IntProperty(
        name="Object Manager Order", options={'HIDDEN'}, default=0)
    bpy.types.Object.c4dom_vis_editor = IntProperty(
        name="Editor Visibility", options={'HIDDEN'}, default=0, min=0, max=2)
    bpy.types.Object.c4dom_vis_render = IntProperty(
        name="Render Visibility", options={'HIDDEN'}, default=0, min=0, max=2)
    bpy.types.Object.c4dom_expanded = BoolProperty(
        name="Expanded in Object Manager", options={'HIDDEN'}, default=False)


def unregister_props():
    for name in ("c4dom_order", "c4dom_vis_editor", "c4dom_vis_render", "c4dom_expanded"):
        try:
            delattr(bpy.types.Object, name)
        except AttributeError:
            pass


def load_expanded_state():
    EXPANDED.clear()
    for ob in bpy.data.objects:
        if ob.c4dom_expanded:
            EXPANDED.add(ob.session_uid)


def store_expanded_state():
    for ob in bpy.data.objects:
        want = ob.session_uid in EXPANDED
        if ob.c4dom_expanded != want and ob.library is None:
            try:
                ob.c4dom_expanded = want
            except (AttributeError, RuntimeError):
                pass
