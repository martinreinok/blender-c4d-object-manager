# C4D Object Manager for Blender

A Cinema 4D style Object Manager for Blender 4.2 and later (tested on 5.3.1).
It shows objects only, as one parent/child hierarchy, with no collections in the way.

![The Object Manager in Blender 5.3](docs/preview.png)

## Install

1. In Blender, open **Edit > Preferences > Get Extensions**.
2. Open the **⌄** menu at the top right and choose **Install from Disk…**.
3. Pick `c4d_object_manager-1.1.0.zip`.

Once it is enabled, the Outliner in your current workspace turns into the Object Manager.
Every other workspace's Outliner changes the first time you open that workspace.

* To go back to Blender's Outliner, click the **Outliner** icon at the right of the Object Manager's header.
* To get the Object Manager again, click the **Null** icon in the Outliner's header.
* To stop the automatic switch, untick **Use instead of the Outliner** in the add-on's preferences.

## Mouse

| Action | What it does |
|---|---|
| Click | Select one object (it becomes active) |
| Ctrl+click | Add an object to the selection, or remove it |
| Shift+click | Select a range of objects |
| Drag in empty space | Box select |
| Click in empty space | Deselect all |
| **Drag onto an object** | Make it a child: it becomes the first child, and the world position is kept |
| **Drag onto the top or bottom edge of an object** | Reorder: put it before or after that object, at the same level |
| **Drag below the list** | Unparent: move it to the top level, at the end |
| Ctrl while dropping | Copy instead of move |
| Click the ▸ arrow | Fold or unfold. Ctrl+click folds or unfolds the whole branch |
| Double-click a name | Rename |
| Right-click | Context menu |
| Drag the column divider | Resize the name column |
| Middle-drag or mouse wheel | Scroll |

## Columns

* **Two dots** are the C4D traffic lights. The top dot is editor visibility and the bottom dot is render visibility.
  * Click to cycle grey (inherit) → green (on) → red (off).
  * Children inherit a red parent unless they are green themselves.
  * Ctrl+click sets the whole branch.
  * Drag up or down across dots to set several objects at once.
  * If you hide something with H or the Outliner, the dot shows it.
* **✓ / ✗** appears on objects with modifiers, the Blender counterpart of C4D generators. It turns all of the object's modifiers on or off.
* **Camera button** appears in the same column on cameras. It works like C4D's camera activation icon:
  * Click it to make that camera the active camera. The button lights up and renders use that camera.
  * Every 3D view that looks through the camera (Numpad 0) switches to it.
  * Views in free perspective stay where they are.
  * With a single 3D view, clicking the button also puts that view into camera view.
  * For C4D's side-by-side setup, split the 3D view (**View > Area > Vertical Split**) and press Numpad 0 in one half. From then on, the button switches that half between cameras, and you roam freely in the other half.
* **Tags** show modifiers (green = generate, purple = deform, orange = physics), constraints and materials (in the material's color).
  * Click a tag to open it in the Properties editor.
  * Ctrl+click a modifier or constraint tag to turn it on or off.
  * Hover over a tag to see its name.

## Keys (mouse over the Object Manager)

| Key | Action |
|---|---|
| Alt+G | Group Objects: put the selection under a new Null (Empty) |
| Shift+G | Expand Object Group: move the children up and delete the Null |
| C | Make Editable: apply modifiers, or turn text and surfaces into meshes |
| Ctrl+J | Connect Objects + Delete (Blender's Join) |
| Del / Backspace / X | Delete. As in C4D, the children are deleted too (you can change this in the preferences) |
| Ctrl+C / Ctrl+V / Ctrl+X | Copy, paste and cut objects, including their children. Pasted objects go to the top |
| Ctrl+D / Shift+D | Duplicate in place, including children |
| Alt+P | Move to top level (unparent), keeping the position |
| Enter | Rename the active object |
| Shift+A | Add menu |
| Ctrl+A / Ctrl+Shift+A, A / Alt+A | Select all / deselect all |
| ↑ ↓ (Shift to extend), ← → | Walk the hierarchy and fold or unfold |
| S, Numpad . | Scroll to the active object |
| Numpad + / − | Unfold all / fold all |
| Ctrl+Z | Undo, as usual |

The header also has a **Search** field. It filters by name and keeps the parents of each match visible.

## Notes on Blender differences

* **Parenting is C4D style.** When you reparent, Blender's hidden "parent inverse" matrix is reset. An object's Location, Rotation and Scale therefore become relative to its new parent, as in C4D, and its world position stays the same.
* **Order is stored on the objects.** Blender has no object order, so the order you set by dragging is saved in the .blend file. New objects appear at the top, as in C4D.
* **Collections still exist underneath.** New objects still go into the active collection, but you never need to look at it. Grouping uses Nulls (Empties), as in C4D.
* **Editor visibility uses Blender's eye (H / Alt+H).** Render visibility uses the camera toggle.
* **Hidden objects cannot be selected in Blender.** Clicking one makes it active, so its properties still show.
* **How it works.** Blender's Python API cannot create new editor types, so the Object Manager is drawn inside a Text Editor area that shows an empty, hidden text called `.Object Manager`. If you disable the add-on, those areas go back to the Outliner.

## Development

Build the installable zip with Blender's extension tool (tests and docs are excluded):

```
mkdir dist
blender --command extension build --source-dir . --output-dir dist
```

Run the tests: a background test for save/reload, then a UI test that drives a real Blender
window with simulated input (about a minute; don't use that Blender window while it runs):

```
python tests/run_tests.py "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe"
```
