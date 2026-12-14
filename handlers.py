# SPDX-License-Identifier: GPL-3.0-or-later
"""App handlers and the background timer."""

import traceback

import bpy
from bpy.app.handlers import persistent

from . import layout as L
from . import model
from .operators import replace_outliner_in_screen
from .prefs import get_prefs

_processed_screens = set()
_state = {"loading": False, "initialized": False}


def _init_file_state():
    model.load_expanded_state()
    model.WATCHER.reset()
    _processed_screens.clear()
    L.STATES.clear()
    _state["initialized"] = True


@persistent
def on_depsgraph_update(scene, depsgraph):
    if _state["loading"] or not _state["initialized"]:
        return
    try:
        model.WATCHER.update(get_prefs().new_objects_on_top)
    except Exception:
        traceback.print_exc()
    for update in depsgraph.updates:
        if (isinstance(update.id, bpy.types.Object) and update.is_updated_transform
                and not update.is_updated_geometry and not update.is_updated_shading):
            continue  # moving objects doesn't change the Object Manager
        model.redraw_om()
        break


@persistent
def on_load_pre(*_args):
    _state["loading"] = True


@persistent
def on_load_post(*_args):
    _state["loading"] = False
    _init_file_state()


@persistent
def on_save_pre(*_args):
    model.store_expanded_state()


@persistent
def on_undo_redo(*_args):
    model.redraw_om()


def tick():
    try:
        if not _state["initialized"]:
            _init_file_state()
        prefs = get_prefs()
        wm = bpy.context.window_manager
        if wm is not None:
            for win in wm.windows:
                screen = win.screen
                if screen is None or screen.is_temporary:
                    continue
                key = screen.as_pointer()
                if key in _processed_screens:
                    continue
                _processed_screens.add(key)
                if prefs.auto_replace_outliner:
                    replace_outliner_in_screen(screen)
        for _win, area in model.iter_om_areas():
            # The Text Editor's own sidebar/footer have no use here: keep them closed.
            space = area.spaces.active
            if space.show_region_ui:
                space.show_region_ui = False
            if space.show_region_footer:
                space.show_region_footer = False
        model.clean_om_text()
    except Exception:
        traceback.print_exc()
    return 0.5


HANDLERS = (
    (bpy.app.handlers.depsgraph_update_post, on_depsgraph_update),
    (bpy.app.handlers.load_pre, on_load_pre),
    (bpy.app.handlers.load_post, on_load_post),
    (bpy.app.handlers.save_pre, on_save_pre),
    (bpy.app.handlers.undo_post, on_undo_redo),
    (bpy.app.handlers.redo_post, on_undo_redo),
)


def register():
    for lst, fn in HANDLERS:
        if fn not in lst:
            lst.append(fn)
    _state["initialized"] = False
    if not bpy.app.background:
        bpy.app.timers.register(tick, first_interval=0.2, persistent=True)


def unregister():
    for lst, fn in HANDLERS:
        if fn in lst:
            lst.remove(fn)
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)
    # Give the areas back to Blender's Outliner.
    try:
        model.store_expanded_state()
        for _win, area in list(model.iter_om_areas()):
            area.type = 'OUTLINER'
    except Exception:
        pass
