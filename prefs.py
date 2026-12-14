# SPDX-License-Identifier: GPL-3.0-or-later
"""Add-on preferences."""

import bpy
from bpy.props import BoolProperty, IntProperty, StringProperty

ADDON_ID = __package__


class C4DOM_Preferences(bpy.types.AddonPreferences):
    bl_idname = ADDON_ID

    auto_replace_outliner: BoolProperty(
        name="Use instead of the Outliner",
        description=(
            "When a workspace is shown, turn its Outliner into the Object Manager "
            "(once per workspace; you can always switch back from the header)"
        ),
        default=True,
    )
    delete_children: BoolProperty(
        name="Deleting a parent deletes its children",
        description="Cinema 4D behaviour: deleting an object also deletes everything below it",
        default=True,
    )
    new_objects_on_top: BoolProperty(
        name="New objects appear at the top",
        description="Cinema 4D behaviour: newly created objects are listed first",
        default=True,
    )
    group_name: StringProperty(
        name="Group Null name",
        description="Name of the Empty created by Group Objects (Alt+G)",
        default="Null",
    )
    row_height: IntProperty(
        name="Row height",
        description="Height of one row in the Object Manager, in pixels at 100% UI scale",
        default=20, min=16, max=40,
    )
    show_tags: BoolProperty(
        name="Show tags",
        description="Show modifier, constraint and material tags to the right of each object",
        default=True,
    )
    show_tree_lines: BoolProperty(
        name="Show hierarchy lines",
        default=True,
    )

    def draw(self, context):
        layout = self.layout
        col = layout.column()
        col.prop(self, "auto_replace_outliner")
        col.prop(self, "delete_children")
        col.prop(self, "new_objects_on_top")
        col.prop(self, "show_tags")
        col.prop(self, "show_tree_lines")
        col.separator()
        col.prop(self, "group_name")
        col.prop(self, "row_height")
        col.separator()
        col.operator("c4dom.replace_outliners", icon='OUTLINER')


class _Defaults:
    auto_replace_outliner = True
    delete_children = True
    new_objects_on_top = True
    group_name = "Null"
    row_height = 20
    show_tags = True
    show_tree_lines = True


def get_prefs():
    try:
        addon = bpy.context.preferences.addons.get(ADDON_ID)
    except AttributeError:
        addon = None
    if addon is None or addon.preferences is None:
        return _Defaults
    return addon.preferences


def register():
    bpy.utils.register_class(C4DOM_Preferences)


def unregister():
    bpy.utils.unregister_class(C4DOM_Preferences)
