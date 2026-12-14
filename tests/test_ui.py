"""UI test of the C4D Object Manager with simulated mouse and keyboard input.

Run through tests/run_tests.py, or directly:
    blender --factory-startup --enable-event-simulate --python tests/test_ui.py -- <out_dir>

Opens a Blender window, drives the Object Manager with simulated events and writes
<out_dir>/results.json plus screenshots.  Blender quits when done.
"""
import json
import os
import sys
import traceback

import bpy
from mathutils import Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _load import load_addon  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = (argv[0] if argv else os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")).rstrip("/\\") + "/"
os.makedirs(OUT, exist_ok=True)

om = load_addon()
from c4d_object_manager import layout as L, model  # noqa: E402

om.register()

RESULTS = []
LOG = []


def check(name, cond, info=""):
    RESULTS.append({"test": name, "ok": bool(cond), "info": str(info)})
    print(("PASS " if cond else "FAIL ") + name + ("  " + str(info) if info else ""))


def mat_close(a, b, tol=1e-4):
    return all(abs(a[i][j] - b[i][j]) < tol for i in range(4) for j in range(4))


wm = bpy.context.window_manager
win = wm.windows[0]


def om_area():
    for a in win.screen.areas:
        if a.type == 'TEXT_EDITOR' and model.is_om_space(a.spaces.active):
            return a
    return None


def om_region():
    a = om_area()
    return next(r for r in a.regions if r.type == 'WINDOW')


def layout():
    a = om_area()
    return L.area_state(a).last


def row_xy(name, part="name", zone=0.5):
    """Window coordinates of a row (zone 0 = top of row, 1 = bottom)."""
    lay = layout()
    reg = om_region()
    for i, row in enumerate(lay.rows):
        if row.name == name:
            top = L.row_top(lay, i)
            y = top - lay.row_h * zone
            if part == "name":
                x = L.name_x(lay, row) + 10
            elif part == "arrow":
                x = L.row_x(lay, row) + lay.arrow_w * 0.5
            elif part == "dot_editor":
                x = lay.dots_x + lay.dots_w * 0.5
                y = top - lay.row_h * 0.3
            elif part == "dot_render":
                x = lay.dots_x + lay.dots_w * 0.5
                y = top - lay.row_h * 0.7
            elif part == "check":
                x = lay.check_x + lay.check_w * 0.5
            elif part == "tag0":
                x = lay.tags_x + lay.tag_w * 0.5
            return int(reg.x + x), int(reg.y + y)
    raise KeyError(name + " not visible; rows=" + str([r.name for r in lay.rows]))


def empty_xy():
    lay = layout()
    reg = om_region()
    y = L.row_top(lay, len(lay.rows)) - lay.row_h * 1.5
    return int(reg.x + lay.split_x * 0.5), int(reg.y + max(4, y))


def ev(t, v, xy, **kw):
    win.event_simulate(type=t, value=v, x=xy[0], y=xy[1], **kw)


def click(xy, **mods):
    ev('MOUSEMOVE', 'NOTHING', xy, **mods)
    ev('LEFTMOUSE', 'PRESS', xy, **mods)
    ev('LEFTMOUSE', 'RELEASE', xy, **mods)


def drag(a, b, **mods):
    ev('MOUSEMOVE', 'NOTHING', a, **mods)
    ev('LEFTMOUSE', 'PRESS', a, **mods)
    steps = 6
    for i in range(1, steps + 1):
        p = (int(a[0] + (b[0] - a[0]) * i / steps), int(a[1] + (b[1] - a[1]) * i / steps))
        ev('MOUSEMOVE', 'NOTHING', p, **mods)
    ev('LEFTMOUSE', 'RELEASE', b, **mods)


def key(t, xy, **mods):
    ev('MOUSEMOVE', 'NOTHING', xy)
    ev(t, 'PRESS', xy, **mods)
    ev(t, 'RELEASE', xy, **mods)


def shot(name):
    path = OUT + name + ".png"
    with bpy.context.temp_override(window=win):
        bpy.ops.screen.screenshot(filepath=path)
    a = om_area()
    LOG.append({"shot": path, "area": [a.x, a.y, a.width, a.height], "win": [win.width, win.height]})


def names(rows=None):
    return [(r.name, r.depth) for r in layout().rows]


class _Objects:
    """Always the live bpy.data.objects (undo replaces the whole database)."""
    def __getitem__(self, k): return bpy.data.objects[k]
    def get(self, k): return bpy.data.objects.get(k)
    def __iter__(self): return iter(bpy.data.objects)
    def __len__(self): return len(bpy.data.objects)
    def new(self, *a): return bpy.data.objects.new(*a)


O = _Objects()


def steps():
    # ------------------------------------------------------------------ setup
    scene = bpy.context.scene
    yield 1.0  # let the timer replace the Outliner
    check("outliner replaced by Object Manager", om_area() is not None)
    if om_area() is None:
        return
    check("OM text is empty and hidden-named", model.om_text(False).as_string() == "")
    # scene content
    mesh = bpy.data.meshes.new("SphereMesh")
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=8, v_segments=6, radius=0.5)
    bm.to_mesh(mesh)
    bm.free()
    sphere = O.new("Sphere", mesh)
    scene.collection.objects.link(sphere)
    sphere.location = (3, 1, 0.5)
    sphere.rotation_euler = (0.3, 0.2, 0.1)
    sphere.modifiers.new("Subdivision", 'SUBSURF')
    mat = bpy.data.materials.new("Red")
    mat.diffuse_color = (0.9, 0.1, 0.1, 1)
    sphere.data.materials.append(mat)
    O["Camera"].location = (5, -4, 3)
    yield 0.6
    check("new object listed first (C4D)", names()[0][0] == "Sphere", names())
    shot("01_initial")

    # ------------------------------------------------------------------ click select
    click(row_xy("Cube"))
    yield 0.4
    check("click selects only Cube", [o.name for o in bpy.context.selected_objects] == ["Cube"],
          [o.name for o in bpy.context.selected_objects])
    check("click makes Cube active", bpy.context.view_layer.objects.active == O["Cube"])

    click(row_xy("Light"), ctrl=True)
    yield 0.4
    sel = sorted(o.name for o in bpy.context.selected_objects)
    check("ctrl+click adds Light", sel == ["Cube", "Light"], sel)
    click(row_xy("Light"), ctrl=True)
    yield 0.4
    sel = sorted(o.name for o in bpy.context.selected_objects)
    check("ctrl+click again removes Light", sel == ["Cube"], sel)

    # ------------------------------------------------------------------ drag to parent
    cube_mw = O["Cube"].matrix_world.copy()
    drag(row_xy("Cube"), row_xy("Camera", zone=0.5))
    yield 0.6
    check("drag onto Camera parents Cube", O["Cube"].parent == O["Camera"], O["Cube"].parent)
    check("parenting keeps world transform", mat_close(O["Cube"].matrix_world, cube_mw))
    check("parent inverse is identity (C4D style)", mat_close(O["Cube"].matrix_parent_inverse, Matrix.Identity(4)))
    check("target unfolded and child shown indented", ("Cube", 1) in names(), names())
    shot("02_parented")

    # ------------------------------------------------------------------ drag to empty = unparent
    drag(row_xy("Cube"), empty_xy())
    yield 0.6
    check("drag to empty space unparents", O["Cube"].parent is None, O["Cube"].parent)
    check("unparent keeps world transform", mat_close(O["Cube"].matrix_world, cube_mw))
    check("unparented object goes to the end", names()[-1][0] == "Cube", names())

    # ------------------------------------------------------------------ reorder
    drag(row_xy("Cube"), row_xy("Sphere", zone=0.1))
    yield 0.6
    check("drop on top edge reorders before", names()[0][0] == "Cube", names())
    check("reorder does not parent", O["Cube"].parent is None)
    drag(row_xy("Cube"), row_xy("Light", zone=0.9))
    yield 0.6
    order = [n for n, d in names()]
    check("drop on bottom edge reorders after", order.index("Cube") == order.index("Light") + 1, order)

    # ------------------------------------------------------------------ Alt+G group
    click(row_xy("Cube"))
    yield 0.2
    click(row_xy("Sphere"), ctrl=True)
    yield 0.3
    sphere_mw = O["Sphere"].matrix_world.copy()
    cube_mw = O["Cube"].matrix_world.copy()
    key('G', row_xy("Light"), alt=True)
    yield 0.6
    null = O.get("Null")
    check("Alt+G creates a Null", null is not None and null.type == 'EMPTY')
    if null is not None:
        check("grouped objects are children of Null",
              O["Cube"].parent == null and O["Sphere"].parent == null)
        check("grouping keeps world transforms",
              mat_close(O["Cube"].matrix_world, cube_mw) and mat_close(O["Sphere"].matrix_world, sphere_mw))
        check("Null selected and active", bpy.context.view_layer.objects.active == null)
    shot("03_grouped")

    # ------------------------------------------------------------------ expand arrow
    click(row_xy("Null", part="arrow"))
    yield 0.4
    check("arrow click unfolds Null", ("Cube", 1) in names() and ("Sphere", 1) in names(), names())

    # ------------------------------------------------------------------ visibility dots
    click(row_xy("Null", part="dot_editor"))
    yield 0.4
    check("editor dot grey -> green", null.c4dom_vis_editor == 1, null.c4dom_vis_editor)
    click(row_xy("Null", part="dot_editor"))
    yield 0.4
    check("editor dot green -> red", null.c4dom_vis_editor == 2, null.c4dom_vis_editor)
    check("red parent hides itself", null.hide_get())
    check("red parent hides children (inheritance)", O["Cube"].hide_get() and O["Sphere"].hide_get())
    click(row_xy("Cube", part="dot_editor"))
    yield 0.4
    check("green child overrides hidden parent", not O["Cube"].hide_get() and O["Sphere"].hide_get())
    click(row_xy("Sphere", part="dot_render"))
    yield 0.4
    check("render dot grey -> green (still rendered)", O["Sphere"].c4dom_vis_render == 1 and not O["Sphere"].hide_render)
    click(row_xy("Sphere", part="dot_render"))
    yield 0.4
    check("render dot green -> red hides from render", O["Sphere"].hide_render)
    shot("04_visibility")
    # reset
    for name in ("Null", "Cube", "Sphere"):
        O[name].c4dom_vis_editor = 0
        O[name].c4dom_vis_render = 0
    model.apply_all(model.Tree(scene), bpy.context.view_layer)
    yield 0.3
    check("visibility reset", not O["Cube"].hide_get() and not O["Sphere"].hide_render)

    # ------------------------------------------------------------------ check column (modifiers)
    click(row_xy("Sphere", part="check"))
    yield 0.4
    check("check toggles modifiers off", not O["Sphere"].modifiers[0].show_viewport)
    click(row_xy("Sphere", part="check"))
    yield 0.4
    check("check toggles modifiers on", O["Sphere"].modifiers[0].show_viewport)

    # ------------------------------------------------------------------ hover tooltip on tag
    ev('MOUSEMOVE', 'NOTHING', row_xy("Sphere", part="tag0"))
    yield 0.4
    st = L.area_state(om_area())
    check("hover over tag registers", st.hover is not None and st.hover.kind == 'TAG',
          st.hover.kind if st.hover else None)
    shot("05_tag_tooltip")
    ev('MOUSEMOVE', 'NOTHING', (100, 600))  # into the 3D view
    yield 0.3
    check("hover cleared after leaving", st.hover is None)

    # ------------------------------------------------------------------ Shift+G expand group
    click(row_xy("Null"))
    yield 0.3
    key('G', row_xy("Null"), shift=True)
    yield 0.6
    check("Shift+G removes the Null", O.get("Null") is None)
    check("Shift+G keeps children at root", O["Cube"].parent is None and O["Sphere"].parent is None)
    check("Shift+G keeps world transforms",
          mat_close(O["Cube"].matrix_world, cube_mw) and mat_close(O["Sphere"].matrix_world, sphere_mw))

    # ------------------------------------------------------------------ Ctrl+drag copy
    count = len(O)
    click(row_xy("Cube"))
    yield 0.3
    drag(row_xy("Cube"), row_xy("Light", zone=0.5), ctrl=True)
    yield 0.8
    copies = [o for o in O if o.name.startswith("Cube.")]
    check("ctrl+drag copies", len(O) == count + 1 and len(copies) == 1, [o.name for o in O])
    if copies:
        check("copy dropped under Light", copies[0].parent == O["Light"], copies[0].parent)
        check("original untouched", O["Cube"].parent is None)

    # ------------------------------------------------------------------ Delete parent deletes children
    click(row_xy("Light"))
    yield 0.3
    key('DEL', row_xy("Light"))
    yield 0.6
    check("Del removes Light", O.get("Light") is None)
    check("Del removes Light's children (C4D)", not any(o.name.startswith("Cube.") for o in O),
          [o.name for o in O])

    # ------------------------------------------------------------------ Undo
    with bpy.context.temp_override(window=win):
        bpy.ops.ed.undo()
    yield 0.8
    check("Ctrl+Z restores deleted objects", O.get("Light") is not None, [o.name for o in O])
    check("OM still draws after undo", layout() is not None and len(layout().rows) >= 4, names())

    # ------------------------------------------------------------------ typing does not touch text
    xy = row_xy("Cube")
    click(xy)
    yield 0.3
    for k in ('Q', 'W', 'E'):
        ev(k, 'PRESS', xy, unicode=k.lower())
        ev(k, 'RELEASE', xy)
    for k in ('TAB', 'BACK_SPACE', 'HOME'):
        ev(k, 'PRESS', xy)
        ev(k, 'RELEASE', xy)
    yield 0.5
    check("typing over OM leaves hidden text empty", model.om_text(False).as_string() == "",
          repr(model.om_text(False).as_string()))
    check("Backspace over OM deleted the selection (Cube)", O.get("Cube") is None)
    with bpy.context.temp_override(window=win):
        bpy.ops.ed.undo()
    yield 0.6
    check("undo brings Cube back", O.get("Cube") is not None)

    # ------------------------------------------------------------------ Box select
    lay = layout()
    a = row_xy(lay.rows[0].name)
    b = row_xy(lay.rows[2].name)
    drag(empty_xy(), (empty_xy()[0], empty_xy()[1]))  # click empty: deselect
    yield 0.3
    check("click on empty space deselects all", not bpy.context.selected_objects,
          [o.name for o in bpy.context.selected_objects])

    # ------------------------------------------------------------------ Double-click rename popup
    xy = row_xy("Sphere")
    ev('MOUSEMOVE', 'NOTHING', xy)
    ev('LEFTMOUSE', 'PRESS', xy)
    ev('LEFTMOUSE', 'RELEASE', xy)
    yield 0.3
    a = om_area()
    with bpy.context.temp_override(window=win, area=a, region=om_region()):
        r = bpy.ops.c4dom.double_click('INVOKE_DEFAULT')
    check("double-click on name opens rename", r == {'FINISHED'}, r)
    yield 0.6
    shot("06_rename_popup")
    ev('ESC', 'PRESS', xy)
    ev('ESC', 'RELEASE', xy)
    yield 0.4

    # ------------------------------------------------------------------ Context menu
    ev('MOUSEMOVE', 'NOTHING', row_xy("Camera"))
    ev('RIGHTMOUSE', 'PRESS', row_xy("Camera"))
    ev('RIGHTMOUSE', 'RELEASE', row_xy("Camera"))
    yield 0.6
    shot("07_context_menu")
    ev('ESC', 'PRESS', row_xy("Camera"))
    ev('ESC', 'RELEASE', row_xy("Camera"))
    yield 0.4

    # ------------------------------------------------------------------ Shift+A add menu
    ev('MOUSEMOVE', 'NOTHING', row_xy("Camera"))
    ev('A', 'PRESS', row_xy("Camera"), shift=True)
    ev('A', 'RELEASE', row_xy("Camera"), shift=True)
    yield 0.6
    shot("08_add_menu")
    ev('ESC', 'PRESS', row_xy("Camera"))
    ev('ESC', 'RELEASE', row_xy("Camera"))
    yield 0.4

    # ------------------------------------------------------------------ Make editable (C)
    click(row_xy("Sphere"))
    yield 0.3
    key('C', row_xy("Sphere"))
    yield 0.6
    check("C applies modifiers (make editable)", len(O["Sphere"].modifiers) == 0
          and len(O["Sphere"].data.polygons) > 48, (len(O["Sphere"].modifiers), len(O["Sphere"].data.polygons)))

    # ------------------------------------------------------------------ many objects + scroll
    for i in range(60):
        e = O.new("Empty_%02d" % i, None)
        bpy.context.scene.collection.objects.link(e)
    yield 0.5
    st = L.area_state(om_area())
    ev('MOUSEMOVE', 'NOTHING', row_xy(layout().rows[0].name))
    for _ in range(5):
        ev('WHEELDOWNMOUSE', 'PRESS', row_xy(layout().rows[0].name))
    yield 0.4
    check("mouse wheel scrolls", st.scroll > 0, st.scroll)
    shot("09_scrolled")
    bpy.context.view_layer.objects.active = O["Light"]
    vis_xy = row_xy(layout().rows[layout().i0 + 1].name)
    key('S', vis_xy)
    yield 0.4
    vis = [layout().rows[i].name for i in range(layout().i0, layout().i1)]
    check("S scrolls to the active object", "Light" in vis, vis)
    bpy.data.batch_remove([o for o in O if o.name.startswith("Empty_")])
    yield 0.4

    # ------------------------------------------------------------------ search filter
    wm.c4dom.filter_text = "cam"
    yield 0.4
    rows = [n for n, d in names()]
    check("search filters rows", rows == ["Camera"], rows)
    wm.c4dom.filter_text = ""
    yield 0.3

    # ------------------------------------------------------------------ keyboard navigation + S
    st = L.area_state(om_area())
    st.scroll = 0
    yield 0.3
    click(row_xy("Camera"))
    yield 0.3
    first = layout().rows[[n for n, d in names()].index("Camera") + 1].name
    key('DOWN_ARROW', row_xy("Camera"))
    yield 0.3
    check("Down arrow selects next row", bpy.context.view_layer.objects.active.name == first,
          bpy.context.view_layer.objects.active.name)
    key('UP_ARROW', row_xy("Camera"))
    yield 0.3
    check("Up arrow selects previous row", bpy.context.view_layer.objects.active.name == "Camera")

    # ------------------------------------------------------------------ viewport selection sync
    for a in win.screen.areas:
        if a.type == 'VIEW_3D':
            v3d = a
    with bpy.context.temp_override(window=win, area=v3d, region=[r for r in v3d.regions if r.type == 'WINDOW'][0]):
        bpy.ops.object.select_all(action='SELECT')
    yield 0.4
    lay = layout()
    decos = [lay.rows[i].deco.selected for i in range(lay.i0, lay.i1) if lay.rows[i].deco]
    check("OM redraws when selecting in the viewport", decos and all(decos), decos)
    with bpy.context.temp_override(window=win, area=v3d, region=[r for r in v3d.regions if r.type == 'WINDOW'][0]):
        bpy.ops.object.select_all(action='DESELECT')
    yield 0.3

    # ------------------------------------------------------------------ copy / paste
    st.scroll = 0
    yield 0.3
    click(row_xy("Camera"))
    yield 0.3
    key('C', row_xy("Camera"), ctrl=True)
    yield 0.3
    n_before = len(O)
    key('V', row_xy("Camera"), ctrl=True)
    yield 0.6
    check("Ctrl+C / Ctrl+V pastes a copy", len(O) == n_before + 1 and O.get("Camera.001") is not None,
          [o.name for o in O if o.name.startswith("Camera")])
    check("pasted object listed first", names()[0][0] == "Camera.001", names()[:3])

    # ------------------------------------------------------------------ Alt+P move to top level
    drag(row_xy("Camera.001"), row_xy("Camera", zone=0.5))
    yield 0.5
    check("drag pasted camera under Camera", O["Camera.001"].parent == O["Camera"])
    click(row_xy("Camera.001"))
    yield 0.3
    key('P', row_xy("Camera.001"), alt=True)
    yield 0.4
    check("Alt+P moves to top level", O["Camera.001"].parent is None)

    # ------------------------------------------------------------------ splitter drag
    lay = layout()
    reg = om_region()
    sx = int(reg.x + lay.split_x)
    sy = int(reg.y + reg.height * 0.5)
    before = lay.split_x
    drag((sx, sy), (sx - 60, sy))
    yield 0.4
    check("column splitter can be dragged", layout().split_x < before - 40, (before, layout().split_x))
    shot("10_wider_tags")

    # ------------------------------------------------------------------ camera button (C4D)
    def views():
        vs = [a for a in win.screen.areas if a.type == 'VIEW_3D']
        return sorted(vs, key=lambda a: a.x)

    def persp(area):
        return area.spaces.active.region_3d.view_perspective

    scn = bpy.context.scene
    scn.camera = O["Camera"]
    views()[0].spaces.active.region_3d.view_perspective = 'PERSP'
    yield 0.3
    click(row_xy("Camera.001", part="check"))
    yield 0.4
    check("camera button sets the scene camera", scn.camera == O["Camera.001"], scn.camera)
    check("single free view switches to camera view", persp(views()[0]) == 'CAMERA', persp(views()[0]))
    check("camera button does not change the selection",
          [o.name for o in bpy.context.selected_objects] == ["Camera.001"],
          [o.name for o in bpy.context.selected_objects])
    # C4D side by side: left looks through the camera, right roams freely.
    v = views()[0]
    with bpy.context.temp_override(window=win, area=v, region=[r for r in v.regions if r.type == 'WINDOW'][0]):
        bpy.ops.screen.area_split(direction='VERTICAL', factor=0.4)
    yield 0.4
    left, right = views()
    check("3D view split in two", left != right and left.x < right.x, [(a.x, a.width) for a in views()])
    right.spaces.active.region_3d.view_perspective = 'PERSP'
    yield 0.3
    click(row_xy("Camera", part="check"))
    yield 0.4
    check("button switches the camera view to Camera", scn.camera == O["Camera"]
          and persp(left) == 'CAMERA', (scn.camera, persp(left)))
    check("free view stays free", persp(right) == 'PERSP', persp(right))
    ev('MOUSEMOVE', 'NOTHING', row_xy("Camera.001", part="check"))
    yield 0.4
    st = L.area_state(om_area())
    check("hover over camera button registers", st.hover is not None and st.hover.kind == 'CHECK',
          st.hover.kind if st.hover else None)
    shot("10b_camera_views")
    click(row_xy("Camera.001", part="check"))
    yield 0.4
    check("clicking again switches the camera view back", scn.camera == O["Camera.001"]
          and persp(left) == 'CAMERA' and persp(right) == 'PERSP', (scn.camera, persp(left), persp(right)))
    left.spaces.active.region_3d.view_perspective = 'PERSP'
    yield 0.3
    click(row_xy("Camera", part="check"))
    yield 0.4
    check("with several free views none is taken over", scn.camera == O["Camera"]
          and persp(left) == 'PERSP' and persp(right) == 'PERSP', (scn.camera, persp(left), persp(right)))
    with bpy.context.temp_override(window=win):
        bpy.ops.ed.undo()
    yield 0.8
    check("Ctrl+Z restores the previous camera", bpy.context.scene.camera == O["Camera.001"],
          bpy.context.scene.camera)

    # ------------------------------------------------------------------ performance with many objects
    import time
    scn = bpy.context.scene
    parent = None
    for i in range(3000):
        e = O.new("Perf_%04d" % i, None)
        scn.collection.objects.link(e)
        if i % 10 == 0:
            parent = e
        else:
            e.parent = parent
        model.set_expanded(e, True)
    yield 0.8
    a = om_area()
    t0 = time.perf_counter()
    for _ in range(5):
        L.compute(bpy.context, a, om_region())
    t_layout = (time.perf_counter() - t0) / 5 * 1000
    check("layout of 3000+ objects is fast (<60 ms)", t_layout < 60, "%.1f ms" % t_layout)
    shot("11_many")

    # ------------------------------------------------------------------ switch back to outliner
    a = om_area()
    with bpy.context.temp_override(window=win, area=a, region=om_region()):
        bpy.ops.c4dom.show_outliner()
    yield 0.4
    check("switch back to Outliner", a.type == 'OUTLINER')
    with bpy.context.temp_override(window=win, area=a, region=a.regions[-1]):
        bpy.ops.c4dom.show()
    yield 0.4
    check("switch to Object Manager again", om_area() is not None)


GEN = steps()


def tick():
    try:
        delay = next(GEN)
        return delay
    except StopIteration:
        pass
    except Exception:
        RESULTS.append({"test": "EXCEPTION", "ok": False, "info": traceback.format_exc()})
        traceback.print_exc()
    json.dump({"results": RESULTS, "log": LOG}, open(OUT + "results.json", "w"), indent=1)
    bpy.ops.wm.quit_blender()
    return None


bpy.app.timers.register(tick, first_interval=0.5)
