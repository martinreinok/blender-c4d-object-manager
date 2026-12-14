# SPDX-License-Identifier: GPL-3.0-or-later
"""C4D Object Manager: a Cinema 4D style Object Manager for Blender.

The Object Manager lives in an editor area (technically a Text Editor showing a hidden,
empty text) that it draws completely by itself:

* a pure object hierarchy, no collections;
* drag and drop to parent (drop on an object), reorder (drop between objects) and
  unparent (drop below the list); hold Ctrl while dropping to copy;
* the two traffic-light dots (editor / render visibility) with C4D inheritance,
  the enable check for objects with modifiers, and tags for modifiers, constraints
  and materials;
* Alt+G group into a Null, Shift+G expand group, C make editable, Del delete,
  double-click to rename, and more (see README.md).
"""

from . import drawing, handlers, keymap, model, operators, prefs, ui


def register():
    model.register_props()
    prefs.register()
    operators.register()
    ui.register()
    drawing.register()
    keymap.register()
    handlers.register()


def unregister():
    handlers.unregister()
    keymap.unregister()
    drawing.unregister()
    ui.unregister()
    operators.unregister()
    prefs.unregister()
    model.unregister_props()
