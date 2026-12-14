# SPDX-License-Identifier: GPL-3.0-or-later
"""Keymap of the Object Manager.

Everything goes into the add-on copy of the Text Editor's "Text Generic" keymap, which
Blender checks before the editor's own shortcuts.  Every operator here polls for the
Object Manager, so normal Text Editors are not affected.

Blender inserts add-on items at the head of the keymap, so items added LAST win.  The
"swallow" items (which stop the Text Editor from typing into its hidden text) are
therefore added first and the real shortcuts after them.
"""

import bpy

KEYMAP_NAME = "Text Generic"
SPACE_TYPE = 'TEXT_EDITOR'

_items = []

# (type, value, ctrl, shift, alt) used by Blender's default Text / Text Generic keymaps.
TEXT_EDITOR_KEYS = [
    ('T', 'PRESS', 1, 0, 0), ('F', 'PRESS', 1, 0, 0), ('J', 'PRESS', 1, 0, 0),
    ('G', 'PRESS', 1, 0, 0), ('H', 'PRESS', 1, 0, 0),
    ('N', 'PRESS', 0, 0, 1), ('O', 'PRESS', 0, 0, 1), ('R', 'PRESS', 0, 0, 1),
    ('S', 'PRESS', 0, 0, 1), ('S', 'PRESS', 1, 1, 1), ('P', 'PRESS', 0, 0, 1),
    ('X', 'PRESS', 1, 0, 0), ('C', 'PRESS', 1, 0, 0), ('V', 'PRESS', 1, 0, 0),
    ('DEL', 'PRESS', 0, 1, 0), ('INSERT', 'PRESS', 1, 0, 0), ('INSERT', 'PRESS', 0, 1, 0),
    ('D', 'PRESS', 1, 0, 0), ('A', 'PRESS', 1, 0, 0), ('A', 'PRESS', 1, 1, 0),
    ('UP_ARROW', 'PRESS', 1, 1, 0), ('DOWN_ARROW', 'PRESS', 1, 1, 0),
    ('TAB', 'PRESS', 0, 0, 0), ('TAB', 'PRESS', 0, 1, 0), ('SLASH', 'PRESS', 1, 0, 0),
    ('HOME', 'PRESS', 0, 0, 0), ('END', 'PRESS', 0, 0, 0),
    ('E', 'PRESS', 1, 0, 0), ('E', 'PRESS', 1, 1, 0),
    ('LEFT_ARROW', 'PRESS', 0, 0, 0), ('RIGHT_ARROW', 'PRESS', 0, 0, 0),
    ('LEFT_ARROW', 'PRESS', 1, 0, 0), ('RIGHT_ARROW', 'PRESS', 1, 0, 0),
    ('UP_ARROW', 'PRESS', 0, 0, 0), ('DOWN_ARROW', 'PRESS', 0, 0, 0),
    ('PAGE_UP', 'PRESS', 0, 0, 0), ('PAGE_DOWN', 'PRESS', 0, 0, 0),
    ('HOME', 'PRESS', 1, 0, 0), ('END', 'PRESS', 1, 0, 0),
    ('HOME', 'PRESS', 0, 1, 0), ('END', 'PRESS', 0, 1, 0),
    ('LEFT_ARROW', 'PRESS', 0, 1, 0), ('RIGHT_ARROW', 'PRESS', 0, 1, 0),
    ('LEFT_ARROW', 'PRESS', 1, 1, 0), ('RIGHT_ARROW', 'PRESS', 1, 1, 0),
    ('UP_ARROW', 'PRESS', 0, 1, 0), ('DOWN_ARROW', 'PRESS', 0, 1, 0),
    ('PAGE_UP', 'PRESS', 0, 1, 0), ('PAGE_DOWN', 'PRESS', 0, 1, 0),
    ('HOME', 'PRESS', 1, 1, 0), ('END', 'PRESS', 1, 1, 0),
    ('DEL', 'PRESS', 0, 0, 0), ('BACK_SPACE', 'PRESS', 0, 0, 0),
    ('BACK_SPACE', 'PRESS', 0, 1, 0), ('DEL', 'PRESS', 1, 0, 0), ('BACK_SPACE', 'PRESS', 1, 0, 0),
    ('INSERT', 'PRESS', 0, 0, 0), ('RET', 'PRESS', 0, 0, 0), ('NUMPAD_ENTER', 'PRESS', 0, 0, 0),
    ('NUMPAD_PLUS', 'PRESS', 1, 0, 0), ('NUMPAD_MINUS', 'PRESS', 1, 0, 0),
]

# Event types swallowed with any modifier.
SWALLOW_ANY = [
    ('TEXTINPUT', 'ANY'),
    ('LEFTMOUSE', 'CLICK_DRAG'),
    ('LEFTMOUSE', 'CLICK'),
    ('LEFTMOUSE', 'RELEASE'),
    ('MIDDLEMOUSE', 'CLICK_DRAG'),
    ('RIGHTMOUSE', 'CLICK'),
]

# (operator, type, value, modifiers, properties)
SHORTCUTS = [
    # Mouse
    ("c4dom.hover", 'MOUSEMOVE', 'ANY', {"any": True}, {}),
    ("c4dom.click", 'LEFTMOUSE', 'PRESS', {"any": True}, {}),
    ("c4dom.double_click", 'LEFTMOUSE', 'DOUBLE_CLICK', {"any": True}, {}),
    ("c4dom.context_menu", 'RIGHTMOUSE', 'PRESS', {"any": True}, {}),
    ("c4dom.pan", 'MIDDLEMOUSE', 'PRESS', {"any": True}, {}),
    ("c4dom.scroll", 'WHEELUPMOUSE', 'PRESS', {"any": True}, {"lines": -2}),
    ("c4dom.scroll", 'WHEELDOWNMOUSE', 'PRESS', {"any": True}, {"lines": 2}),
    ("c4dom.scroll", 'TRACKPADPAN', 'ANY', {"any": True}, {}),
    # Editing (Cinema 4D shortcuts first, then Blender habits)
    ("c4dom.delete", 'DEL', 'PRESS', {}, {}),
    ("c4dom.delete", 'BACK_SPACE', 'PRESS', {}, {}),
    ("c4dom.delete", 'X', 'PRESS', {}, {}),
    ("c4dom.group", 'G', 'PRESS', {"alt": True}, {}),
    ("c4dom.ungroup", 'G', 'PRESS', {"shift": True}, {}),
    ("c4dom.unparent", 'P', 'PRESS', {"alt": True}, {}),
    ("c4dom.make_editable", 'C', 'PRESS', {}, {}),
    ("c4dom.join", 'J', 'PRESS', {"ctrl": True}, {}),
    ("c4dom.copy", 'C', 'PRESS', {"ctrl": True}, {}),
    ("c4dom.paste", 'V', 'PRESS', {"ctrl": True}, {}),
    ("c4dom.cut", 'X', 'PRESS', {"ctrl": True}, {}),
    ("c4dom.duplicate", 'D', 'PRESS', {"ctrl": True}, {}),
    ("c4dom.duplicate", 'D', 'PRESS', {"shift": True}, {}),
    ("c4dom.rename", 'RET', 'PRESS', {}, {}),
    ("c4dom.rename", 'NUMPAD_ENTER', 'PRESS', {}, {}),
    ("c4dom.add_menu", 'A', 'PRESS', {"shift": True}, {}),
    # Selection
    ("c4dom.select_all", 'A', 'PRESS', {"ctrl": True}, {"action": 'SELECT'}),
    ("c4dom.select_all", 'A', 'PRESS', {"ctrl": True, "shift": True}, {"action": 'DESELECT'}),
    ("c4dom.select_all", 'A', 'PRESS', {}, {"action": 'SELECT'}),
    ("c4dom.select_all", 'A', 'PRESS', {"alt": True}, {"action": 'DESELECT'}),
    ("c4dom.select_all", 'I', 'PRESS', {"ctrl": True}, {"action": 'INVERT'}),
    ("c4dom.navigate", 'UP_ARROW', 'PRESS', {}, {"direction": 'UP'}),
    ("c4dom.navigate", 'DOWN_ARROW', 'PRESS', {}, {"direction": 'DOWN'}),
    ("c4dom.navigate", 'UP_ARROW', 'PRESS', {"shift": True}, {"direction": 'UP', "extend": True}),
    ("c4dom.navigate", 'DOWN_ARROW', 'PRESS', {"shift": True}, {"direction": 'DOWN', "extend": True}),
    ("c4dom.navigate", 'LEFT_ARROW', 'PRESS', {}, {"direction": 'LEFT'}),
    ("c4dom.navigate", 'RIGHT_ARROW', 'PRESS', {}, {"direction": 'RIGHT'}),
    # View
    ("c4dom.scroll_to_active", 'S', 'PRESS', {}, {}),
    ("c4dom.scroll_to_active", 'NUMPAD_PERIOD', 'PRESS', {}, {}),
    ("c4dom.expand_all", 'NUMPAD_PLUS', 'PRESS', {}, {"expand": True}),
    ("c4dom.expand_all", 'NUMPAD_MINUS', 'PRESS', {}, {"expand": False}),
]


def _add(km, idname, type, value, mods=None, props=None):
    mods = mods or {}
    kmi = km.keymap_items.new(idname, type, value, **mods)
    for key, val in (props or {}).items():
        setattr(kmi.properties, key, val)
    _items.append((km, kmi))
    return kmi


def _shortcut_combos():
    combos = set()
    for _op, type, value, mods, _props in SHORTCUTS:
        if mods.get("any"):
            continue
        combos.add((type, value, int(mods.get("ctrl", 0)), int(mods.get("shift", 0)),
                    int(mods.get("alt", 0))))
    return combos


def _text_editor_combos():
    """Default combos plus whatever the active keymap preset adds to the Text Editor."""
    combos = set(TEXT_EDITOR_KEYS)
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.active if wm is not None else None
    if kc is not None:
        for name in ("Text", "Text Generic"):
            km = kc.keymaps.get(name)
            if km is None:
                continue
            for kmi in km.keymap_items:
                if kmi.idname.startswith("c4dom.") or kmi.any or kmi.oskey == 1:
                    continue
                if kmi.type in {'TEXTINPUT', 'MOUSEMOVE'} or kmi.type.startswith(("TIMER", "NDOF")):
                    continue
                if kmi.ctrl < 0 or kmi.shift < 0 or kmi.alt < 0:
                    continue
                combos.add((kmi.type, kmi.value, int(kmi.ctrl), int(kmi.shift), int(kmi.alt)))
    return combos


def register():
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm is not None else None
    if kc is None:  # background mode
        return
    km = kc.keymaps.new(name=KEYMAP_NAME, space_type=SPACE_TYPE)

    # 1. Swallow Text Editor shortcuts (lowest priority).
    used = _shortcut_combos()
    for type, value in SWALLOW_ANY:
        _add(km, "c4dom.swallow", type, value, {"any": True})
    for combo in sorted(_text_editor_combos() - used):
        type, value, ctrl, shift, alt = combo
        try:
            _add(km, "c4dom.swallow", type, value, {"ctrl": bool(ctrl), "shift": bool(shift), "alt": bool(alt)})
        except (TypeError, ValueError):
            pass

    # 2. Real shortcuts (added last = highest priority).
    for op, type, value, mods, props in SHORTCUTS:
        _add(km, op, type, value, mods, props)

    # 3. Window-wide: clear the hover highlight when the mouse leaves the Object Manager.
    km_win = kc.keymaps.new(name="Window", space_type='EMPTY')
    _add(km_win, "c4dom.hover_clear", 'MOUSEMOVE', 'ANY', {"any": True})


def unregister():
    for km, kmi in _items:
        try:
            km.keymap_items.remove(kmi)
        except (ReferenceError, RuntimeError):
            pass
    _items.clear()
