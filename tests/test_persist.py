"""Background test: fold state and order survive save + reload; new objects go on top.

    blender -b --factory-startup --python tests/test_persist.py -- <out_dir>
"""
import json
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _load import load_addon  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = argv[0] if argv else os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)

om = load_addon()
from c4d_object_manager import handlers, model  # noqa: E402

om.register()
handlers._init_file_state()
results = []


def check(name, cond, info=""):
    results.append({"test": name, "ok": bool(cond), "info": str(info)})
    print(("PASS " if cond else "FAIL ") + name + ("  " + str(info) if info else ""))


cube, cam = bpy.data.objects["Cube"], bpy.data.objects["Camera"]
cube.parent = cam
model.set_expanded(cam, True)
cam.c4dom_order = 7
path = os.path.join(OUT, "persist.blend")
bpy.ops.wm.save_as_mainfile(filepath=path)
model.EXPANDED.clear()
bpy.ops.wm.open_mainfile(filepath=path)

cam = bpy.data.objects["Camera"]
check("fold state survives save + reload", model.is_expanded(cam))
check("children stay folded", not model.is_expanded(bpy.data.objects["Cube"]))
check("order survives save + reload", cam.c4dom_order == 7, cam.c4dom_order)

new = bpy.data.objects.new("Fresh", None)
bpy.context.scene.collection.objects.link(new)
bpy.context.view_layer.update()
check("new object gets a top-of-list order", new.c4dom_order < 0, new.c4dom_order)

om.unregister()
check("unregister is clean", not hasattr(bpy.types.Object, "c4dom_order"))
json.dump({"results": results}, open(os.path.join(OUT, "persist_results.json"), "w"), indent=1)
