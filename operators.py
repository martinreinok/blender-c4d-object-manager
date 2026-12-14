# SPDX-License-Identifier: GPL-3.0-or-later
"""Operators of the Object Manager."""

import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty
from bpy.types import Operator
from mathutils import Matrix, Vector

from . import layout as L
from . import model
from .prefs import get_prefs

RENAME = {"name": ""}


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------

def om_poll(context):
    return model.is_om_space(context.space_data)


def om_region_poll(context):
    region = context.region
    return om_poll(context) and region is not None and region.type == 'WINDOW'


def object_mode(context):
    return context.mode == 'OBJECT'


def leave_edit_mode(context, ob):
    """Picking another object in the Object Manager returns to Object Mode (C4D has no modes)."""
    if context.mode != 'OBJECT' and ob != context.view_layer.objects.active:
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except RuntimeError:
            pass


def push_undo(message):
    try:
        bpy.ops.ed.undo_push(message=message)
    except RuntimeError:
        pass


def show_properties_tab(tab):
    """Switch every Properties editor to ``tab`` (retried once the editor has redrawn)."""

    def apply():
        wm = bpy.context.window_manager
        for win in wm.windows:
            if win.screen is None:
                continue
            for area in win.screen.areas:
                if area.type == 'PROPERTIES':
                    try:
                        area.spaces.active.context = tab
                        area.tag_redraw()
                    except (TypeError, AttributeError):
                        pass
        return None

    apply()
    bpy.app.timers.register(apply, first_interval=0.1)


def call_rename_popup(ob):
    RENAME["name"] = ob.name
    bpy.ops.wm.call_panel(name="C4DOM_PT_rename", keep_open=False)


def duplicate_subtrees(context, tree, tops):
    """Duplicate ``tops`` with everything below them; return the new top objects."""
    objs = []
    for top in tops:
        objs.append(top)
        objs.extend(tree.descendants(top))
    for i, ob in enumerate(objs):
        try:
            ob["_c4dom_src"] = i
        except (TypeError, AttributeError):
            pass
    model.select_only(context, objs, active=tops[0])
    bpy.ops.object.duplicate(linked=False)
    new = list(context.selected_objects)
    by_src = {}
    for ob in new:
        idx = ob.get("_c4dom_src")
        if idx is not None:
            by_src[idx] = ob
    for ob in objs + new:
        if "_c4dom_src" in ob:
            del ob["_c4dom_src"]
    index = {ob: i for i, ob in enumerate(objs)}
    return [by_src[index[t]] for t in tops if index[t] in by_src]


def view3d_spaces(window=None):
    """(area, space) of every 3D View, in ``window`` or in all windows."""
    wm = bpy.context.window_manager
    windows = [window] if window is not None else list(wm.windows)
    out = []
    for win in windows:
        if win is None or win.screen is None:
            continue
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                space = area.spaces.active
                if space.region_3d is not None:
                    out.append((area, space))
    return out


def set_active_camera(context, cam):
    """C4D's camera button. Return True if the scene camera changed.

    Blender already does what C4D's side-by-side setup does: every 3D View that looks
    through the scene camera (Numpad 0) switches to the new camera, while views in free
    perspective stay where they are. Only when no view looks through a camera and the
    window has a single 3D View does that view switch to the camera, as in C4D.
    """
    scene = context.scene
    changed = scene.camera != cam
    if changed:
        scene.camera = cam
    all_views = view3d_spaces()
    if not any(space.region_3d.view_perspective == 'CAMERA' for _a, space in all_views):
        here = view3d_spaces(context.window)
        if len(here) == 1:
            here[0][1].region_3d.view_perspective = 'CAMERA'
    for area, _space in all_views:
        area.tag_redraw()
    return changed


def finish_tree(context):
    """Push inherited visibility to Blender after a hierarchy change."""
    tree = model.Tree(context.scene)
    model.apply_all(tree, context.view_layer)
    model.redraw_om()


# --------------------------------------------------------------------------------------
# Mouse: click, drag & drop, dots, box select, splitter, scrollbar
# --------------------------------------------------------------------------------------

class C4DOM_OT_click(Operator):
    bl_idname = "c4dom.click"
    bl_label = "Object Manager Click"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return om_region_poll(context)

    # -- invoke ---------------------------------------------------------------------
    def invoke(self, context, event):
        model.clean_om_text()
        self.area = context.area
        self.st = L.area_state(self.area)
        self.st.overlay = None
        self.lay = lay = L.compute(context, self.area, context.region)
        mx, my = event.mouse_region_x, event.mouse_region_y
        self.start = (mx, my)
        self.ctrl = event.ctrl or event.oskey
        self.shift = event.shift
        self.changed = False
        self.timer = None
        self.mode = None
        hit = L.hit_test(lay, mx, my)
        self.hit = hit
        vl = context.view_layer

        if hit.kind == 'SPLITTER':
            self.mode = 'SPLIT'
            self.right0 = lay.W - lay.split_x
            return self.begin_modal(context, 'MOVE_X')

        if hit.kind == 'SCROLLBAR':
            self.mode = 'SCROLLBAR'
            self.scroll0 = lay.scroll
            return self.begin_modal(context)

        if hit.kind == 'EMPTY':
            if not (self.ctrl or self.shift):
                if context.selected_objects:
                    model.select_only(context, [])
                    self.changed = True
            self.mode = 'BOX'
            return self.begin_modal(context)

        row = lay.rows[hit.index]
        ob = row.obj

        if hit.kind == 'ARROW':
            state = not row.expanded
            model.set_expanded(ob, state)
            if self.ctrl:  # C4D: Ctrl+click folds/unfolds the whole branch
                for d in lay.tree.descendants(ob):
                    if lay.tree.kids(d):
                        model.set_expanded(d, state)
            model.redraw_om()
            return {'FINISHED'}

        if hit.kind in {'DOT_EDITOR', 'DOT_RENDER'}:
            self.which = 'EDITOR' if hit.kind == 'DOT_EDITOR' else 'RENDER'
            tree = lay.tree
            model.adopt_visibility(tree, vl, self.which)
            attr = model.VIS[self.which][0]
            self.new_mode = model.next_mode(getattr(ob, attr))
            self.dot_done = set()
            self.set_dot(context, ob)
            self.mode = 'DOTS'
            return self.begin_modal(context)

        if hit.kind == 'CHECK':
            if ob.type == 'CAMERA':
                if set_active_camera(context, ob):
                    push_undo("Set Active Camera")
                model.redraw_om()
                return {'FINISHED'}
            mods = list(ob.modifiers)
            if not mods:
                return {'CANCELLED'}
            state = not any(m.show_viewport for m in mods)
            for m in mods:
                m.show_viewport = state
                m.show_render = state
            push_undo("Enable Modifiers" if state else "Disable Modifiers")
            model.redraw_om()
            return {'FINISHED'}

        if hit.kind == 'TAG':
            return self.click_tag(context, row, hit.sub)

        # Row (name / icon / empty part of the right columns).
        leave_edit_mode(context, ob)
        if self.shift:
            anchor = L.find_row(lay, vl.objects.active)
            if anchor < 0:
                anchor = hit.index
            lo, hi = sorted((anchor, hit.index))
            objs = [lay.rows[i].obj for i in range(lo, hi + 1)]
            if self.ctrl:
                objs = list(context.selected_objects) + objs
            model.select_only(context, objs, active="KEEP")
            if vl.objects.active is None:
                model.set_active(vl, ob)
            push_undo("Select")
            model.redraw_om()
            return {'FINISHED'}

        self.row_ob = ob
        self.reselect = False
        if self.ctrl:
            self.toggle = True
        else:
            self.toggle = False
            if not model.is_selected(ob, vl):
                model.select_only(context, [ob], active=ob)
                self.changed = True
            else:
                if vl.objects.active != ob:
                    model.set_active(vl, ob)
                    self.changed = True
                self.reselect = len(context.selected_objects) > 1
        model.redraw_om()
        self.mode = 'PENDING'
        return self.begin_modal(context)

    def begin_modal(self, context, cursor=None):
        context.window_manager.modal_handler_add(self)
        if cursor:
            context.window.cursor_modal_set(cursor)
        return {'RUNNING_MODAL'}

    # -- modal ----------------------------------------------------------------------
    def modal(self, context, event):
        try:
            return self.modal_step(context, event)
        except ReferenceError:
            self.cleanup(context)
            return {'CANCELLED'}

    def modal_step(self, context, event):
        st, lay = self.st, self.lay
        mx, my = event.mouse_region_x, event.mouse_region_y

        if event.type in {'ESC', 'RIGHTMOUSE', 'WINDOW_DEACTIVATE'} and event.value in {'PRESS', 'NOTHING'}:
            self.cleanup(context)
            if self.changed:
                push_undo("Select")
            return {'CANCELLED'}

        if event.type == 'TIMER' and self.mode == 'DRAG':
            self.autoscroll(my)
            self.update_drag(context, event, mx, my)
            return {'RUNNING_MODAL'}

        if event.type in {'LEFT_CTRL', 'RIGHT_CTRL', 'OSKEY'} and self.mode == 'DRAG':
            self.update_drag(context, event, mx, my)
            return {'RUNNING_MODAL'}

        if event.type == 'MOUSEMOVE':
            if self.mode == 'PENDING':
                threshold = context.preferences.inputs.drag_threshold_mouse
                if abs(mx - self.start[0]) + abs(my - self.start[1]) > threshold:
                    self.start_drag(context)
            if self.mode == 'DRAG':
                self.update_drag(context, event, mx, my)
            elif self.mode == 'SPLIT':
                st.right_w = self.right0 - (mx - self.start[0])
                model.redraw_om()
            elif self.mode == 'SCROLLBAR':
                ratio = lay.content_h / max(1.0, lay.H)
                st.scroll = max(0.0, min(lay.max_scroll, self.scroll0 - (my - self.start[1]) * ratio))
                model.redraw_om()
            elif self.mode == 'BOX':
                st.overlay = {"kind": 'BOX', "start": self.start, "mouse": (mx, my)}
                model.redraw_om()
            elif self.mode == 'DOTS':
                i = L.row_index_at(lay, my)
                if 0 <= i < len(lay.rows):
                    self.set_dot(context, lay.rows[i].obj)
            return {'RUNNING_MODAL'}

        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            return self.release(context, event, mx, my)

        return {'RUNNING_MODAL'}

    # -- release --------------------------------------------------------------------
    def release(self, context, event, mx, my):
        vl = context.view_layer
        mode = self.mode
        result = {'FINISHED'}
        if mode == 'PENDING':
            ob = self.row_ob
            if self.toggle:
                state = not model.is_selected(ob, vl)
                model.set_selected(ob, state, vl)
                if state:
                    model.set_active(vl, ob)
                elif vl.objects.active == ob:
                    model.set_active(vl, None)
                self.changed = True
            elif self.reselect:
                model.select_only(context, [ob], active=ob)
                self.changed = True
            if self.changed:
                push_undo("Select")
        elif mode == 'DRAG':
            target = self.target
            copy = event.ctrl or event.oskey
            if target is not None and target[2] and self.do_drop(context, target, copy):
                push_undo("Copy Objects" if copy else "Move Objects")
            else:
                result = {'CANCELLED'}
                if self.changed:
                    push_undo("Select")
        elif mode == 'BOX':
            lay = self.lay
            y0, y1 = sorted((self.start[1], my))
            message = "Deselect All"
            if abs(my - self.start[1]) > 2:
                i_top = L.row_index_at(lay, y1)
                i_bot = L.row_index_at(lay, y0)
                i_top = max(0, i_top)
                i_bot = min(len(lay.rows) - 1, i_bot)
                objs = [lay.rows[i].obj for i in range(i_top, i_bot + 1)]
                if self.ctrl or self.shift:
                    objs = list(context.selected_objects) + objs
                model.select_only(context, objs, active="KEEP")
                self.changed = True
                message = "Box Select"
            if self.changed:
                push_undo(message)
        elif mode == 'DOTS':
            push_undo("Object Visibility")
        self.cleanup(context)
        return result

    def cleanup(self, context):
        self.st.overlay = None
        if self.timer is not None:
            context.window_manager.event_timer_remove(self.timer)
            self.timer = None
        try:
            context.window.cursor_modal_restore()
        except (AttributeError, ReferenceError):
            pass
        model.redraw_om()

    # -- visibility dots ------------------------------------------------------------
    def set_dot(self, context, ob):
        if ob in self.dot_done:
            return
        self.dot_done.add(ob)
        attr = model.VIS[self.which][0]
        targets = [ob]
        if self.ctrl:  # C4D: Ctrl+click sets the whole branch
            targets += self.lay.tree.descendants(ob)
        for t in targets:
            model._set_int(t, attr, self.new_mode)
        model.apply_visibility(self.lay.tree, context.view_layer, self.which)
        model.redraw_om()

    # -- tags -----------------------------------------------------------------------
    def click_tag(self, context, row, index):
        ob = row.obj
        tags = row.deco.tags if row.deco is not None else L.object_tags(ob)
        if not (0 <= index < len(tags)):
            return {'CANCELLED'}
        tag = tags[index]
        if self.ctrl and tag.kind in {'MOD', 'CON'}:
            if tag.kind == 'MOD':
                mod = ob.modifiers[tag.index]
                mod.show_viewport = not mod.show_viewport
                mod.show_render = mod.show_viewport
            else:
                con = ob.constraints[tag.index]
                con.enabled = not con.enabled
            push_undo("Toggle Tag")
            model.redraw_om()
            return {'FINISHED'}
        leave_edit_mode(context, ob)
        model.select_only(context, [ob], active=ob)
        if tag.kind == 'MOD':
            try:
                ob.modifiers.active = ob.modifiers[tag.index]
            except (AttributeError, TypeError):
                pass
            show_properties_tab('MODIFIER')
        elif tag.kind == 'CON':
            try:
                ob.constraints.active = ob.constraints[tag.index]
            except (AttributeError, TypeError):
                pass
            show_properties_tab('CONSTRAINT')
        elif tag.kind == 'MAT':
            ob.active_material_index = tag.index
            show_properties_tab('MATERIAL')
        push_undo("Select Tag")
        model.redraw_om()
        return {'FINISHED'}

    # -- drag & drop ----------------------------------------------------------------
    def start_drag(self, context):
        vl = context.view_layer
        tree = self.lay.tree
        if self.toggle and not model.is_selected(self.row_ob, vl):
            model.set_selected(self.row_ob, True, vl)
            self.changed = True
        sel = model.selected_objects(context, tree)
        if self.row_ob not in sel:
            sel.append(self.row_ob)
        self.tops = tree.top_level(sel)
        self.dragged = set(self.tops)
        n = len(self.tops)
        self.label = self.tops[0].name + ("  +%d" % (n - 1) if n > 1 else "")
        self.mode = 'DRAG'
        self.target = None
        self.timer = context.window_manager.event_timer_add(0.03, window=context.window)
        context.window.cursor_modal_set('HAND_CLOSED')

    def update_drag(self, context, event, mx, my):
        lay = self.lay
        lay.scroll = self.st.scroll
        self.target = L.drop_target(lay, mx, my, self.dragged)
        self.st.overlay = {
            "kind": 'DRAG', "target": self.target, "mouse": (mx, my),
            "label": self.label, "copy": event.ctrl or event.oskey,
        }
        model.redraw_om()

    def autoscroll(self, my):
        lay, st = self.lay, self.st
        zone = lay.row_h
        speed = 0.0
        if my > lay.H - zone:
            speed = -(my - (lay.H - zone)) * 0.5 - 2
        elif my < zone:
            speed = (zone - my) * 0.5 + 2
        if speed:
            st.scroll = max(0.0, min(float(lay.max_scroll), st.scroll + speed))
            lay.scroll = st.scroll

    def do_drop(self, context, target, copy):
        kind, ti, _valid = target
        lay = self.lay
        tree = lay.tree
        vl = context.view_layer
        tops = list(self.tops)
        model.adopt_all(tree, vl)

        row_ob = lay.rows[ti].obj if kind != 'ROOT_END' else None
        if kind == 'ROOT_END':
            parent = None
        elif kind == 'INTO':
            parent = row_ob
        else:
            parent = tree.parent_of.get(row_ob)

        if copy:
            if context.mode != 'OBJECT':
                return False
            tops = duplicate_subtrees(context, tree, tops)
            if not tops:
                return False
            tree = model.Tree(context.scene)

        moving = set(tops)
        siblings = [s for s in tree.kids(parent) if s not in moving]
        if kind == 'INTO':
            index = 0
        elif kind == 'ROOT_END':
            index = len(siblings)
        else:
            if row_ob in moving or row_ob not in siblings:
                return False
            index = siblings.index(row_ob) + (1 if kind == 'AFTER' else 0)

        model.move_objects(tree, tops, parent, index)
        if kind == 'INTO':
            model.set_expanded(parent, True)
        context.view_layer.update()
        model.apply_all(model.Tree(context.scene), vl)
        if copy:
            model.select_only(context, tops, active=tops[0])
        model.redraw_om()
        return True


class C4DOM_OT_double_click(Operator):
    bl_idname = "c4dom.double_click"
    bl_label = "Object Manager Double Click"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return om_region_poll(context)

    def invoke(self, context, event):
        lay = L.compute(context, context.area, context.region)
        hit = L.hit_test(lay, event.mouse_region_x, event.mouse_region_y)
        if hit.kind == 'ROW':
            ob = lay.rows[hit.index].obj
            model.select_only(context, [ob], active=ob)
            call_rename_popup(ob)
            return {'FINISHED'}
        # Anything else: let Blender re-send it as a normal click.
        return {'PASS_THROUGH'}


class C4DOM_OT_context_menu(Operator):
    bl_idname = "c4dom.context_menu"
    bl_label = "Object Manager Context Menu"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return om_region_poll(context)

    def invoke(self, context, event):
        lay = L.compute(context, context.area, context.region)
        hit = L.hit_test(lay, event.mouse_region_x, event.mouse_region_y)
        if hit.index >= 0 and hit.kind not in {'EMPTY', 'SPLITTER', 'SCROLLBAR'}:
            ob = lay.rows[hit.index].obj
            leave_edit_mode(context, ob)
            if not model.is_selected(ob, context.view_layer):
                model.select_only(context, [ob], active=ob)
                push_undo("Select")
            else:
                model.set_active(context.view_layer, ob)
            model.redraw_om()
        bpy.ops.wm.call_menu(name="C4DOM_MT_context")
        return {'FINISHED'}


class C4DOM_OT_scroll(Operator):
    bl_idname = "c4dom.scroll"
    bl_label = "Scroll Object Manager"
    bl_options = {'INTERNAL'}

    lines: IntProperty(default=0)

    @classmethod
    def poll(cls, context):
        return om_region_poll(context)

    def invoke(self, context, event):
        st = L.area_state(context.area)
        lay = L.compute(context, context.area, context.region, decorate=False)
        if event.type == 'TRACKPADPAN':
            st.scroll += event.mouse_y - event.mouse_prev_y
        else:
            st.scroll += self.lines * lay.row_h
        st.scroll = max(0.0, min(float(lay.max_scroll), st.scroll))
        model.redraw_om()
        return {'FINISHED'}


class C4DOM_OT_pan(Operator):
    bl_idname = "c4dom.pan"
    bl_label = "Pan Object Manager"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return om_region_poll(context)

    def invoke(self, context, event):
        self.st = L.area_state(context.area)
        self.lay = L.compute(context, context.area, context.region, decorate=False)
        self.y0 = event.mouse_region_y
        self.s0 = self.st.scroll
        context.window_manager.modal_handler_add(self)
        context.window.cursor_modal_set('SCROLL_Y')
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            s = self.s0 + (event.mouse_region_y - self.y0)
            self.st.scroll = max(0.0, min(float(self.lay.max_scroll), s))
            model.redraw_om()
        elif event.value == 'RELEASE' or event.type == 'ESC':
            context.window.cursor_modal_restore()
            return {'FINISHED'}
        return {'RUNNING_MODAL'}


class C4DOM_OT_hover(Operator):
    bl_idname = "c4dom.hover"
    bl_label = "Object Manager Hover"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return om_region_poll(context)

    def invoke(self, context, event):
        area = context.area
        st = L.area_state(area)
        lay = st.last
        if L.clear_hover_everywhere(except_area=area):
            model.redraw_om()
        if lay is None or st.overlay is not None:
            return {'PASS_THROUGH'}
        mx, my = event.mouse_region_x, event.mouse_region_y
        try:
            hit = L.hit_test(lay, mx, my)
        except ReferenceError:
            return {'PASS_THROUGH'}
        old = st.hover.key() if st.hover is not None else None
        st.hover = hit
        if hit.key() != old:
            st.hover_xy = (mx, my)
            area.tag_redraw()
        context.window.cursor_set('MOVE_X' if hit.kind == 'SPLITTER' else 'DEFAULT')
        return {'PASS_THROUGH'}


class C4DOM_OT_hover_clear(Operator):
    """Remove the hover highlight once the mouse has left the Object Manager"""
    bl_idname = "c4dom.hover_clear"
    bl_label = "Object Manager Hover Clear"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return L.any_hover()

    def invoke(self, context, event):
        region = context.region
        if region is not None and region.type == 'WINDOW' and model.is_om_space(context.space_data):
            return {'PASS_THROUGH'}
        if L.clear_hover_everywhere():
            model.redraw_om()
        return {'PASS_THROUGH'}


# --------------------------------------------------------------------------------------
# Selection
# --------------------------------------------------------------------------------------

class C4DOM_OT_select_all(Operator):
    bl_idname = "c4dom.select_all"
    bl_label = "Select All"
    bl_options = {'REGISTER', 'UNDO'}

    action: EnumProperty(items=(
        ('SELECT', "Select", ""),
        ('DESELECT', "Deselect", ""),
        ('TOGGLE', "Toggle", ""),
        ('INVERT', "Invert", ""),
    ), default='SELECT')

    @classmethod
    def poll(cls, context):
        return om_poll(context)

    def execute(self, context):
        vl = context.view_layer
        objs = list(vl.objects)
        action = self.action
        if action == 'TOGGLE':
            action = 'DESELECT' if context.selected_objects else 'SELECT'
        for ob in objs:
            if action == 'SELECT':
                state = True
            elif action == 'DESELECT':
                state = False
            else:
                state = not model.is_selected(ob, vl)
            model.set_selected(ob, state, vl)
        model.redraw_om()
        return {'FINISHED'}


class C4DOM_OT_select_children(Operator):
    bl_idname = "c4dom.select_children"
    bl_label = "Select Children"
    bl_description = "Add everything below the selected objects to the selection"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return om_poll(context) and bool(context.selected_objects)

    def execute(self, context):
        tree = model.Tree(context.scene)
        vl = context.view_layer
        for ob in model.selected_objects(context, tree):
            model.set_expanded(ob, True)
            for d in tree.descendants(ob):
                model.set_selected(d, True, vl)
        model.redraw_om()
        return {'FINISHED'}


class C4DOM_OT_navigate(Operator):
    bl_idname = "c4dom.navigate"
    bl_label = "Walk Navigation"
    bl_options = {'INTERNAL', 'UNDO'}

    direction: EnumProperty(items=(
        ('UP', "Up", ""), ('DOWN', "Down", ""), ('LEFT', "Left", ""), ('RIGHT', "Right", ""),
    ))
    extend: BoolProperty(default=False)

    @classmethod
    def poll(cls, context):
        return om_poll(context)

    def execute(self, context):
        area = context.area
        region = next((r for r in area.regions if r.type == 'WINDOW'), None)
        if region is None:
            return {'CANCELLED'}
        st = L.area_state(area)
        lay = L.compute(context, area, region, decorate=False)
        if not lay.rows:
            return {'CANCELLED'}
        vl = context.view_layer
        idx = L.find_row(lay, vl.objects.active)
        if idx < 0:
            target = lay.rows[0].obj
        else:
            row = lay.rows[idx]
            target = row.obj
            if self.direction == 'UP':
                target = lay.rows[max(0, idx - 1)].obj
            elif self.direction == 'DOWN':
                target = lay.rows[min(len(lay.rows) - 1, idx + 1)].obj
            elif self.direction == 'LEFT':
                if row.expanded:
                    model.set_expanded(row.obj, False)
                    model.redraw_om()
                    return {'FINISHED'}
                parent = lay.tree.parent_of.get(row.obj)
                if parent is not None:
                    target = parent
            elif self.direction == 'RIGHT':
                if row.has_children and not row.expanded:
                    model.set_expanded(row.obj, True)
                    model.redraw_om()
                    return {'FINISHED'}
                if row.expanded and idx + 1 < len(lay.rows):
                    target = lay.rows[idx + 1].obj
        leave_edit_mode(context, target)
        if self.extend:
            model.set_selected(target, True, vl)
            model.set_active(vl, target)
        else:
            model.select_only(context, [target], active=target)
        lay = L.compute(context, area, region, decorate=False)
        i = L.find_row(lay, target)
        if i >= 0:
            L.ensure_visible(lay, st, i)
        model.redraw_om()
        return {'FINISHED'}


class C4DOM_OT_scroll_to_active(Operator):
    bl_idname = "c4dom.scroll_to_active"
    bl_label = "Scroll to First Active"
    bl_description = "Unfold the hierarchy above the active object and scroll to it"

    @classmethod
    def poll(cls, context):
        return om_poll(context)

    def execute(self, context):
        vl = context.view_layer
        tree = model.Tree(context.scene)
        target = vl.objects.active
        if target is None or target not in tree.parent_of:
            sel = model.selected_objects(context, tree)
            if not sel:
                return {'CANCELLED'}
            order = {o: i for i, o in enumerate(tree.dfs())}
            target = min(sel, key=lambda o: order.get(o, 0))
        for anc in tree.ancestors(target):
            model.set_expanded(anc, True)
        area = context.area
        region = next((r for r in area.regions if r.type == 'WINDOW'), None)
        if region is not None:
            st = L.area_state(area)
            lay = L.compute(context, area, region, decorate=False)
            i = L.find_row(lay, target)
            if i >= 0:
                st.scroll = max(0.0, i * lay.row_h - lay.H * 0.4)
        model.redraw_om()
        return {'FINISHED'}


class C4DOM_OT_expand_all(Operator):
    bl_idname = "c4dom.expand_all"
    bl_label = "Unfold All"

    expand: BoolProperty(default=True)

    @classmethod
    def poll(cls, context):
        return om_poll(context)

    def execute(self, context):
        tree = model.Tree(context.scene)
        for ob, kids in tree.children.items():
            if ob is not None and kids:
                model.set_expanded(ob, self.expand)
        model.redraw_om()
        return {'FINISHED'}


# --------------------------------------------------------------------------------------
# Hierarchy editing
# --------------------------------------------------------------------------------------

class C4DOM_OT_group(Operator):
    bl_idname = "c4dom.group"
    bl_label = "Group Objects"
    bl_description = "Put the selected objects under a new Null (Empty), like Cinema 4D's Alt+G"
    bl_options = {'REGISTER', 'UNDO'}

    center: BoolProperty(
        name="Null at Selection Center",
        description="Place the Null at the center of the grouped objects instead of the origin",
        default=False,
    )

    @classmethod
    def poll(cls, context):
        return om_poll(context) and object_mode(context) and bool(context.selected_objects)

    def execute(self, context):
        scene, vl = context.scene, context.view_layer
        tree = model.Tree(scene)
        model.adopt_all(tree, vl)
        sel = model.selected_objects(context, tree)
        if not sel:
            return {'CANCELLED'}
        tops = tree.top_level(sel)
        first = tops[0]
        parent = tree.parent_of.get(first)
        siblings = list(tree.kids(parent))

        null = bpy.data.objects.new(get_prefs().group_name or "Null", None)
        null.empty_display_type = 'PLAIN_AXES'
        coll = next((c for c in first.users_collection if c.library is None), scene.collection)
        coll.objects.link(null)

        parent_world = parent.matrix_world.copy() if parent is not None else Matrix.Identity(4)
        basis = Matrix.Identity(4)
        if self.center:
            center = sum((t.matrix_world.translation for t in tops), Vector()) / len(tops)
            basis = Matrix.Translation(parent_world.inverted_safe() @ center)
        if parent is not None:
            null.parent = parent
            null.matrix_parent_inverse = Matrix.Identity(4)
        null.matrix_basis = basis
        null_world = parent_world @ basis

        moving = set(tops)
        before = [s for s in siblings[:siblings.index(first)] if s not in moving]
        rest = [s for s in siblings if s not in moving]
        model.renumber(before + [null] + rest[len(before):])
        for top in tops:
            model.reparent(top, null, null_world)
        model.renumber(tops)
        model.set_expanded(null, False)

        context.view_layer.update()
        finish_tree(context)
        model.select_only(context, [null], active=null)
        return {'FINISHED'}


class C4DOM_OT_ungroup(Operator):
    bl_idname = "c4dom.ungroup"
    bl_label = "Expand Object Group"
    bl_description = (
        "Move the children of the selected objects one level up and delete the "
        "selected Nulls, like Cinema 4D's Shift+G"
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return om_poll(context) and object_mode(context) and bool(context.selected_objects)

    def execute(self, context):
        scene, vl = context.scene, context.view_layer
        tree = model.Tree(scene)
        model.adopt_all(tree, vl)
        groups = [o for o in model.selected_objects(context, tree) if tree.kids(o)]
        if not groups:
            self.report({'INFO'}, "No selected object has children")
            return {'CANCELLED'}
        remove, released = [], []
        order = {o: i for i, o in enumerate(tree.dfs())}
        groups.sort(key=lambda o: order.get(o, 0), reverse=True)  # deepest first
        for group in groups:
            tree = model.Tree(scene)
            parent = tree.parent_of.get(group)
            kids = list(tree.kids(group))
            siblings = list(tree.kids(parent))
            idx = siblings.index(group)
            for kid in kids:
                model.reparent(kid, parent)
            rest = [s for s in siblings if s != group]
            is_null = group.type == 'EMPTY' and group.instance_type == 'NONE'
            middle = kids if is_null else [group] + kids
            model.renumber(rest[:idx] + middle + rest[idx:])
            released.extend(kids)
            if is_null:
                remove.append(group)
        released = [o for o in released if o not in set(remove)]
        if remove:
            bpy.data.batch_remove(remove)
        context.view_layer.update()
        finish_tree(context)
        model.select_only(context, released, active=released[0] if released else "KEEP")
        return {'FINISHED'}


class C4DOM_OT_unparent(Operator):
    bl_idname = "c4dom.unparent"
    bl_label = "Move to Top Level"
    bl_description = "Take the selected objects out of their parents, keeping their position"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return om_poll(context) and bool(context.selected_objects)

    def execute(self, context):
        scene, vl = context.scene, context.view_layer
        tree = model.Tree(scene)
        model.adopt_all(tree, vl)
        tops = [t for t in tree.top_level(model.selected_objects(context, tree))
                if tree.parent_of.get(t) is not None]
        if not tops:
            return {'CANCELLED'}
        root_anc = tree.ancestors(tops[0])[-1]
        roots = [r for r in tree.kids(None) if r not in set(tops)]
        index = roots.index(root_anc) + 1 if root_anc in roots else len(roots)
        model.move_objects(tree, tops, None, index)
        context.view_layer.update()
        finish_tree(context)
        return {'FINISHED'}


class C4DOM_OT_delete(Operator):
    bl_idname = "c4dom.delete"
    bl_label = "Delete"
    bl_description = "Delete the selected objects (and, like Cinema 4D, their children)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return om_poll(context) and object_mode(context) and bool(context.selected_objects)

    def execute(self, context):
        scene, vl = context.scene, context.view_layer
        tree = model.Tree(scene)
        sel = model.selected_objects(context, tree)
        if not sel:
            return {'CANCELLED'}
        doomed = set(sel)
        if get_prefs().delete_children:
            for ob in sel:
                doomed.update(tree.descendants(ob))
        else:
            # Blender behaviour, but keep the orphans where they are.
            for ob in tree.top_level(sel):
                new_parent = tree.parent_of.get(ob)
                while new_parent in doomed:
                    new_parent = tree.parent_of.get(new_parent)
                for d in tree.descendants(ob):
                    if d not in doomed and tree.parent_of.get(d) in doomed:
                        model.reparent(d, new_parent)
        doomed = [ob for ob in doomed if ob.library is None]
        bpy.data.batch_remove(doomed)
        model.redraw_om()
        return {'FINISHED'}


class C4DOM_OT_duplicate(Operator):
    bl_idname = "c4dom.duplicate"
    bl_label = "Duplicate"
    bl_description = "Duplicate the selected objects with their children, in place"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return om_poll(context) and object_mode(context) and bool(context.selected_objects)

    def execute(self, context):
        tree = model.Tree(context.scene)
        tops = tree.top_level(model.selected_objects(context, tree))
        new = duplicate_subtrees(context, tree, tops)
        if not new:
            return {'CANCELLED'}
        model.select_only(context, new, active=new[0])
        model.redraw_om()
        return {'FINISHED'}


class C4DOM_OT_copy(Operator):
    bl_idname = "c4dom.copy"
    bl_label = "Copy"
    bl_description = "Copy the selected objects and their children to the clipboard buffer"

    @classmethod
    def poll(cls, context):
        return om_poll(context) and object_mode(context) and bool(context.selected_objects)

    def execute(self, context):
        tree = model.Tree(context.scene)
        vl = context.view_layer
        sel = model.selected_objects(context, tree)
        active = vl.objects.active
        objs = list(sel)
        for top in tree.top_level(sel):
            objs.extend(tree.descendants(top))
        model.select_only(context, objs, active="KEEP")
        bpy.ops.view3d.copybuffer()
        model.select_only(context, sel, active=active)
        self.report({'INFO'}, "Copied %d object(s)" % len(set(objs)))
        return {'FINISHED'}


class C4DOM_OT_paste(Operator):
    bl_idname = "c4dom.paste"
    bl_label = "Paste"
    bl_description = "Paste objects from the clipboard buffer at the top of the hierarchy"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return om_poll(context) and object_mode(context)

    def execute(self, context):
        scene = context.scene
        before = set(scene.objects)
        if 'FINISHED' not in bpy.ops.view3d.pastebuffer(autoselect=True):
            return {'CANCELLED'}
        pasted = [o for o in scene.objects if o not in before]
        if not pasted:
            return {'CANCELLED'}
        pasted_set = set(pasted)
        tops = [o for o in pasted if o.parent not in pasted_set]
        for top in tops:
            if top.parent is not None:
                # The original parent was not copied: unparent, keeping the position.
                mw = top.parent.matrix_world @ top.matrix_parent_inverse @ top.matrix_basis
                top.parent = None
                top.matrix_parent_inverse = Matrix.Identity(4)
                top.matrix_basis = mw
        tree = model.Tree(scene)
        tops = [t for t in tree.kids(None) if t in pasted_set]
        roots = [r for r in tree.kids(None) if r not in pasted_set]
        model.renumber(tops + roots)
        model.select_only(context, pasted, active=tops[0] if tops else pasted[0])
        context.view_layer.update()
        finish_tree(context)
        return {'FINISHED'}


class C4DOM_OT_cut(Operator):
    bl_idname = "c4dom.cut"
    bl_label = "Cut"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return om_poll(context) and object_mode(context) and bool(context.selected_objects)

    def execute(self, context):
        bpy.ops.c4dom.copy()
        bpy.ops.c4dom.delete()
        return {'FINISHED'}


class C4DOM_OT_make_editable(Operator):
    bl_idname = "c4dom.make_editable"
    bl_label = "Make Editable"
    bl_description = (
        "Cinema 4D's 'C': bake modifiers into the mesh, turn text into curves and "
        "beveled/extruded curves, surfaces and metaballs into meshes"
    )
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return om_poll(context) and object_mode(context) and bool(context.selected_objects)

    def execute(self, context):
        sel = list(context.selected_objects)
        vl = context.view_layer
        active = vl.objects.active
        to_mesh, to_curve = [], []
        for ob in sel:
            if ob.library is not None:
                continue
            if ob.type == 'MESH':
                if len(ob.modifiers):
                    to_mesh.append(ob)
            elif ob.type == 'CURVE':
                cu = ob.data
                if cu.bevel_depth > 0 or cu.extrude > 0 or cu.bevel_object is not None or len(ob.modifiers):
                    to_mesh.append(ob)
            elif ob.type == 'FONT':
                cu = ob.data
                (to_mesh if (cu.bevel_depth > 0 or cu.extrude > 0) else to_curve).append(ob)
            elif ob.type in {'SURFACE', 'META'}:
                to_mesh.append(ob)
        if not (to_mesh or to_curve):
            self.report({'INFO'}, "Nothing to make editable: the selection is already editable")
            return {'CANCELLED'}
        for objs, target in ((to_mesh, 'MESH'), (to_curve, 'CURVE')):
            if objs:
                model.select_only(context, objs, active=objs[0])
                bpy.ops.object.convert(target=target)
        keep = []
        for o in sel:
            try:
                if o.name in bpy.data.objects:
                    keep.append(o)
            except ReferenceError:
                pass
        model.select_only(context, keep, active=active if active in keep else "KEEP")
        model.redraw_om()
        return {'FINISHED'}


class C4DOM_OT_join(Operator):
    bl_idname = "c4dom.join"
    bl_label = "Connect Objects + Delete"
    bl_description = "Join the selected objects into the active one (Blender's Join)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return om_poll(context) and object_mode(context) and len(context.selected_objects) > 1

    def execute(self, context):
        vl = context.view_layer
        sel = context.selected_objects
        if vl.objects.active not in sel:
            model.set_active(vl, sel[0])
        result = bpy.ops.object.join()
        model.redraw_om()
        return result


class C4DOM_OT_add_null(Operator):
    bl_idname = "c4dom.add_null"
    bl_label = "Add Null"
    bl_description = "Add a Null (Empty) at the 3D cursor"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return om_poll(context) and object_mode(context)

    def execute(self, context):
        null = bpy.data.objects.new("Null", None)
        null.empty_display_type = 'PLAIN_AXES'
        null.location = context.scene.cursor.location
        coll = context.collection if context.collection is not None else context.scene.collection
        if coll.library is not None:
            coll = context.scene.collection
        coll.objects.link(null)
        model.select_only(context, [null], active=null)
        model.redraw_om()
        return {'FINISHED'}


class C4DOM_OT_rename(Operator):
    bl_idname = "c4dom.rename"
    bl_label = "Rename"
    bl_description = "Rename the active object"

    @classmethod
    def poll(cls, context):
        return om_poll(context) and context.view_layer.objects.active is not None

    def execute(self, context):
        call_rename_popup(context.view_layer.objects.active)
        return {'FINISHED'}


class C4DOM_OT_add_menu(Operator):
    bl_idname = "c4dom.add_menu"
    bl_label = "Add Object"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return om_poll(context) and object_mode(context)

    def execute(self, context):
        bpy.ops.wm.call_menu(name="VIEW3D_MT_add")
        return {'FINISHED'}


class C4DOM_OT_swallow(Operator):
    """Eats Text Editor shortcuts while the mouse is over the Object Manager"""
    bl_idname = "c4dom.swallow"
    bl_label = "Object Manager (no action)"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return om_poll(context)

    def invoke(self, context, event):
        return {'FINISHED'}

    def execute(self, context):
        return {'FINISHED'}


# --------------------------------------------------------------------------------------
# Switching between Outliner and Object Manager
# --------------------------------------------------------------------------------------

class C4DOM_OT_show(Operator):
    bl_idname = "c4dom.show"
    bl_label = "Object Manager"
    bl_description = "Show the Cinema 4D style Object Manager in this area"

    @classmethod
    def poll(cls, context):
        return context.area is not None

    def execute(self, context):
        model.make_om_area(context.area)
        return {'FINISHED'}


class C4DOM_OT_show_outliner(Operator):
    bl_idname = "c4dom.show_outliner"
    bl_label = "Outliner"
    bl_description = "Switch this area back to Blender's Outliner"

    @classmethod
    def poll(cls, context):
        return context.area is not None

    def execute(self, context):
        context.area.type = 'OUTLINER'
        return {'FINISHED'}


def replace_outliner_in_screen(screen):
    """Turn the biggest Outliner of ``screen`` into an Object Manager. Returns True if done."""
    if any(a.type == 'TEXT_EDITOR' and model.is_om_space(a.spaces.active) for a in screen.areas):
        return False
    outliners = [a for a in screen.areas if a.type == 'OUTLINER']
    if not outliners:
        return False
    area = max(outliners, key=lambda a: a.width * a.height)
    model.make_om_area(area)
    return True


class C4DOM_OT_replace_outliners(Operator):
    bl_idname = "c4dom.replace_outliners"
    bl_label = "Use Object Manager in Open Workspaces"
    bl_description = "Turn the Outliner of every open window into the Object Manager"

    def execute(self, context):
        done = 0
        for win in context.window_manager.windows:
            if win.screen is not None and replace_outliner_in_screen(win.screen):
                done += 1
        self.report({'INFO'}, "Object Manager shown in %d area(s)" % done)
        return {'FINISHED'}


classes = (
    C4DOM_OT_click,
    C4DOM_OT_double_click,
    C4DOM_OT_context_menu,
    C4DOM_OT_scroll,
    C4DOM_OT_pan,
    C4DOM_OT_hover,
    C4DOM_OT_hover_clear,
    C4DOM_OT_select_all,
    C4DOM_OT_select_children,
    C4DOM_OT_navigate,
    C4DOM_OT_scroll_to_active,
    C4DOM_OT_expand_all,
    C4DOM_OT_group,
    C4DOM_OT_ungroup,
    C4DOM_OT_unparent,
    C4DOM_OT_delete,
    C4DOM_OT_duplicate,
    C4DOM_OT_copy,
    C4DOM_OT_paste,
    C4DOM_OT_cut,
    C4DOM_OT_make_editable,
    C4DOM_OT_join,
    C4DOM_OT_add_null,
    C4DOM_OT_rename,
    C4DOM_OT_add_menu,
    C4DOM_OT_swallow,
    C4DOM_OT_show,
    C4DOM_OT_show_outliner,
    C4DOM_OT_replace_outliners,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
