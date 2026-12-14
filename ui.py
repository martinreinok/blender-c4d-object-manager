# SPDX-License-Identifier: GPL-3.0-or-later
"""Header, menus and popups of the Object Manager."""

import bpy
from bpy.props import PointerProperty, StringProperty
from bpy.types import Menu, Panel, PropertyGroup

from . import model
from .operators import RENAME


def _redraw(_self, _context):
    model.redraw_om()


class C4DOM_Settings(PropertyGroup):
    filter_text: StringProperty(
        name="Search",
        description="Show only objects whose name contains this text (and their parents)",
        default="",
        options={'TEXTEDIT_UPDATE'},
        update=_redraw,
    )


# --------------------------------------------------------------------------------------
# Menus
# --------------------------------------------------------------------------------------

def draw_object_items(layout):
    layout.operator("c4dom.group", text="Group Objects", icon='EMPTY_AXIS')
    layout.operator("c4dom.ungroup", text="Expand Object Group")
    layout.operator("c4dom.unparent", text="Move to Top Level")
    layout.separator()
    layout.operator("c4dom.make_editable", text="Make Editable")
    layout.operator("c4dom.join", text="Connect Objects + Delete")
    layout.separator()
    layout.operator("c4dom.duplicate", text="Duplicate", icon='DUPLICATE')
    layout.operator("c4dom.copy", text="Copy", icon='COPYDOWN')
    layout.operator("c4dom.paste", text="Paste", icon='PASTEDOWN')
    layout.operator("c4dom.delete", text="Delete", icon='TRASH')


class C4DOM_MT_objects(Menu):
    bl_label = "Objects"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'EXEC_DEFAULT'
        layout.operator("c4dom.add_null", text="Null", icon='EMPTY_AXIS')
        layout.menu("VIEW3D_MT_add", text="Add", icon='ADD')
        layout.separator()
        draw_object_items(layout)
        layout.separator()
        layout.operator("c4dom.rename", text="Rename")
        layout.operator("c4dom.select_children", text="Select Children")
        op = layout.operator("c4dom.select_all", text="Select All")
        op.action = 'SELECT'
        op = layout.operator("c4dom.select_all", text="Deselect All")
        op.action = 'DESELECT'


class C4DOM_MT_view(Menu):
    bl_label = "View"

    def draw(self, context):
        layout = self.layout
        layout.operator("c4dom.scroll_to_active", text="Scroll to First Active")
        layout.separator()
        layout.operator("c4dom.expand_all", text="Unfold All").expand = True
        layout.operator("c4dom.expand_all", text="Fold All").expand = False
        layout.separator()
        prefs = context.preferences.addons.get(__package__)
        if prefs is not None:
            layout.prop(prefs.preferences, "show_tags")
            layout.prop(prefs.preferences, "show_tree_lines")
        layout.separator()
        layout.operator("c4dom.show_outliner", text="Switch to Blender Outliner", icon='OUTLINER')
        layout.operator("screen.area_dupli", text="Open in New Window", icon='WINDOW')


class C4DOM_MT_context(Menu):
    bl_label = "Object Manager"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'EXEC_DEFAULT'
        layout.operator("c4dom.rename", text="Rename", icon='SORTALPHA')
        layout.operator("c4dom.select_children", text="Select Children")
        layout.separator()
        draw_object_items(layout)
        layout.separator()
        layout.operator("c4dom.add_null", text="Add Null", icon='EMPTY_AXIS')
        layout.separator()
        layout.operator("c4dom.expand_all", text="Unfold All").expand = True
        layout.operator("c4dom.expand_all", text="Fold All").expand = False


class C4DOM_PT_rename(Panel):
    bl_space_type = 'TEXT_EDITOR'
    bl_region_type = 'HEADER'
    bl_label = "Rename Object"
    bl_ui_units_x = 14

    def draw(self, context):
        layout = self.layout
        ob = bpy.data.objects.get(RENAME["name"])
        if ob is None:
            layout.label(text="Object not found")
            return
        row = layout.row()
        row.activate_init = True
        row.label(icon='OBJECT_DATA')
        row.prop(ob, "name", text="")


# --------------------------------------------------------------------------------------
# Text Editor header: draw the Object Manager header in OM areas
# --------------------------------------------------------------------------------------

_original_text_header_draw = None


def draw_om_header(layout, context):
    layout.template_header()
    row = layout.row(align=True)
    row.menu("C4DOM_MT_view")
    row.menu("C4DOM_MT_objects")
    layout.separator_spacer()
    settings = context.window_manager.c4dom
    row = layout.row(align=True)
    row.ui_units_x = 8
    row.prop(settings, "filter_text", text="", icon='VIEWZOOM')
    layout.separator_spacer()
    layout.operator("c4dom.show_outliner", text="", icon='OUTLINER')


def text_header_draw(self, context):
    if model.is_om_space(context.space_data):
        draw_om_header(self.layout, context)
    elif _original_text_header_draw is not None:
        _original_text_header_draw(self, context)


def outliner_header_button(self, context):
    self.layout.operator("c4dom.show", text="", icon='EMPTY_AXIS')


classes = (
    C4DOM_Settings,
    C4DOM_MT_objects,
    C4DOM_MT_view,
    C4DOM_MT_context,
    C4DOM_PT_rename,
)


def register():
    global _original_text_header_draw
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.c4dom = PointerProperty(type=C4DOM_Settings)
    header = bpy.types.TEXT_HT_header
    _original_text_header_draw = header.draw
    header.draw = text_header_draw
    bpy.types.OUTLINER_HT_header.append(outliner_header_button)


def unregister():
    global _original_text_header_draw
    bpy.types.OUTLINER_HT_header.remove(outliner_header_button)
    if _original_text_header_draw is not None:
        bpy.types.TEXT_HT_header.draw = _original_text_header_draw
        _original_text_header_draw = None
    del bpy.types.WindowManager.c4dom
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
