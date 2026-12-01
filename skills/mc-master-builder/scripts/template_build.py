#!/usr/bin/env python3
"""TEMPLATE - copy to /home/claude/work/<name>.py, edit `build()`, run it.

    python3 /home/claude/work/<name>.py            # writes pack + preview + materials into /mnt/user-data/outputs

What it does for you: builds -> QA -> exports the .mcaddon (with place_* functions) -> validates -> renders the contact sheet.
Then LOOK at the sheet (view the PNG), review with references/design-playbook.md section 10, fix, run again.
"""
import os
import subprocess
import sys



def _find_skill():
    """Folder that contains SKILL.md + scripts/mcb (works even after this file was copied elsewhere)."""
    for c in (os.environ.get("MCB_SKILL_DIR"), os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
              "/mnt/skills/user/mc-master-builder", "/mnt/skills/examples/mc-master-builder",
              "/mnt/skills/public/mc-master-builder", "/mnt/user-data/mc-master-builder"):
        if c and os.path.isdir(os.path.join(c, "scripts", "mcb")):
            return c
    raise SystemExit("mc-master-builder not found: set MCB_SKILL_DIR to the folder containing SKILL.md")


SKILL = _find_skill()
sys.path.insert(0, os.path.join(SKILL, "scripts"))
from mcb import *  # noqa: E402,F401,F403

NAME = "mybuild"            # file/structure name: lowercase a-z 0-9 _  (short: the player types it)
TITLE = "My Build"          # pack display name
NAMESPACE = "mcbuilder"     # structure id = NAMESPACE:NAME
OUT = os.environ.get("MCB_OUT", "/mnt/user-data/outputs")
GROUND = 1                  # 1 if layer y=0 is the ground/foundation layer (load with ~ ~-1 ~), else 0


def build(seed=1):
    W, H, D = 60, 40, 60    # PLAN the size first; keep content inside (watch b.report() for clipped operations)
    b = Build((W, H, D), NAME, seed=seed)
    # ---- ground -----------------------------------------------------------------------------
    b.fill(0, 0, 0, W - 1, 0, D - 1, Mix(("grass_block", 10), ("dirt", 1), ("coarse_dirt", 1)))
    # ---- massing, then roofs, openings, details, landscaping, lighting ------------------------
    # b.fill(...) / b.cylinder(...) / gable_roof(...) / house(...) / tower(...) / tree(...)
    return b


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    b = build()
    print(b.report())
    print("QA:", qa(b))
    pack = make_pack({NAME: b}, f"{OUT}/{NAME}.mcaddon", TITLE, namespace=NAMESPACE, ground=GROUND)
    render_sheet(b, f"{OUT}/{NAME}_preview.png")
    open(f"{OUT}/{NAME}_materials.txt", "w").write(materials_text(b))
    subprocess.run([sys.executable, os.path.join(SKILL, "scripts", "validate.py"), pack["path"]])
    for s in pack["structures"]:
        print(s["load"], " | centered:", s["load_centered"])
    print(materials_text(b, 10))
