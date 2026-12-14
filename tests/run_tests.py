"""Run all tests against a Blender executable.

    python tests/run_tests.py "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe"

The UI test opens a Blender window for about a minute; Blender's real mouse and keyboard
input is blocked while it runs (--enable-event-simulate).  Blender's temp folder is
redirected to tests/out/tmp so your own session-recovery file (quit.blend) is untouched.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")


def run(blender, args, name):
    env = dict(os.environ)
    tmp = os.path.join(OUT, "tmp")
    os.makedirs(tmp, exist_ok=True)
    env["TEMP"] = env["TMP"] = env["TMPDIR"] = tmp
    print("== " + name)
    subprocess.run([blender, *args], env=env, timeout=600,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def report(path):
    if not os.path.exists(path):
        print("   no results written: " + path)
        return False
    results = json.load(open(path))["results"]
    for r in results:
        if not r["ok"]:
            print("   FAIL " + r["test"] + "  " + r["info"])
    passed = sum(r["ok"] for r in results)
    print("   %d / %d passed" % (passed, len(results)))
    return passed == len(results)


def main():
    blender = sys.argv[1] if len(sys.argv) > 1 else "blender"
    os.makedirs(OUT, exist_ok=True)
    for f in ("results.json", "persist_results.json"):
        if os.path.exists(os.path.join(OUT, f)):
            os.remove(os.path.join(OUT, f))
    run(blender, ["-b", "--factory-startup", "--python", os.path.join(HERE, "test_persist.py"), "--", OUT],
        "persistence (background)")
    ok1 = report(os.path.join(OUT, "persist_results.json"))
    run(blender, ["--factory-startup", "--enable-event-simulate",
                  "--python", os.path.join(HERE, "test_ui.py"), "--", OUT], "user interface")
    ok2 = report(os.path.join(OUT, "results.json"))
    sys.exit(0 if (ok1 and ok2) else 1)


if __name__ == "__main__":
    main()
