"""Blender 2.49b (Python 2.6) side of the NIFScripts animation/skinning harness.

Runs one test case per Blender process:
    blender.exe -b <base.blend> -P run_case.py
with environment variables:
    NIF_CASE     case name (see bottom of file)
    NIF_OUTDIR   output directory for this case (created if missing)
    NIF_REPO     optional path to the NIF scripts repo; when set its
                 scripts/bpymodules, scripts/export and scripts/import are
                 put first on sys.path (otherwise the deployed scripts in the
                 Blender install are used)
    NIF_FIXTURE_DIR  directory with skeleton.nif/idle.kf produced by the
                     prepare_fixture case (for import_merged / import_direct)
    NIF_ASSETS   real creature folder with skeleton.nif + idle.kf (for the
                 optional creature_* cases)
"""
import json
import os
import sys

import Blender
from Blender import Armature, Mathutils, Object, Scene

OUTDIR = os.environ["NIF_OUTDIR"]
CASE = os.environ["NIF_CASE"]
REPO = os.environ.get("NIF_REPO", "")
FIXTURE_DIR = os.environ.get("NIF_FIXTURE_DIR", "")
ASSETS = os.environ.get("NIF_ASSETS", "")

if REPO:
    for sub in ("scripts/bpymodules", "scripts/export", "scripts/import"):
        sys.path.insert(0, os.path.join(REPO, sub))
else:
    scripts_dir = Blender.Get("scriptsdir")
    for sub in ("bpymodules", "export", "import"):
        p = os.path.join(scripts_dir, sub)
        if p not in sys.path:
            sys.path.insert(0, p)

import nif_common
from nif_common import NifConfig, NifFormat
from export_nif import NifExport
import import_nif


def log(*args):
    print " ".join([str(x) for x in args])
    sys.stdout.flush()


# Blender GUI calls are not available in background mode.  The NIF scripts
# call msg_progress() on every step and PupMenu() to report errors.
nif_common.NifImportExport.msg_progress = lambda self, message, progbar=None: None


def _pupmenu(msg):
    log("PUPMENU " + str(msg))


Blender.Draw.PupMenu = _pupmenu


def ensure_dir(path):
    if path and not os.path.isdir(path):
        os.makedirs(path)


def select_only(ob):
    for o in Object.Get():
        o.sel = 0
    ob.sel = 1


def export_cfg(path, **kw):
    cfg = dict(NifConfig.DEFAULTS)
    cfg.update({
        "EXPORT_FILE": path,
        "EXPORT_VERSION": "Oblivion",
        "EXPORT_ANIMATION": 2,
        "IMPORT_ANIMATION": False,
        "LOG_LEVEL": 30,
    })
    cfg.update(kw)
    return cfg


def import_cfg(path, **kw):
    cfg = dict(NifConfig.DEFAULTS)
    cfg.update({
        "IMPORT_FILE": path,
        "IMPORT_ANIMATION": True,
        "IMPORT_KEYFRAMEFILE": "",
        "IMPORT_SCALE_CORRECTION": 0.1,
        "LOG_LEVEL": 30,
    })
    cfg.update(kw)
    return cfg


def add_bone(arm_data, name, parent, head, tail):
    b = Armature.Editbone()
    b.name = name
    b.head = Mathutils.Vector(head)
    b.tail = Mathutils.Vector(tail)
    if parent is not None:
        b.parent = parent
    arm_data.bones[name] = b
    return b


def build_rig(scene, scaled=False):
    """Armature object named 'Scene Root' (so exported NIF root is the
    armature itself, like vanilla skeletons)."""
    arm_data = Armature.Armature("HarnessRig")
    arm_data.envelopes = False
    arm_data.vertexGroups = True
    arm_obj = Object.New("Armature", "Scene Root")
    arm_obj.link(arm_data)
    scene.objects.link(arm_obj)
    arm_data.makeEditable()
    b1 = add_bone(arm_data, "Bip01", None, (0, 0, 0), (0, 0, 10))
    b2 = add_bone(arm_data, "Bip01 Anim", b1, (0, 0, 10), (0, 5, 10))
    add_bone(arm_data, "Bip01 Static", b1, (5, 0, 10), (5, 0, 20))
    if scaled:
        b4 = add_bone(arm_data, "Bip01 Scaled", b1, (10, 0, 10), (10, 5, 10))
        add_bone(arm_data, "Bip01 ScaleAnim", b1, (15, 0, 10), (15, 5, 10))
    arm_data.update()
    return arm_obj


def new_action(arm_obj, name):
    act = Armature.NLA.NewAction()
    act.name = name
    act.setActive(arm_obj)
    return act


def key_rot(arm_obj, bone_name, frame, quat_wxyz):
    pb = arm_obj.getPose().bones[bone_name]
    pb.quat = Mathutils.Quaternion(quat_wxyz)
    pb.insertKey(arm_obj, frame, Object.Pose.ROT)


def key_rot_axis(arm_obj, bone_name, frame, axis, degrees):
    # Blender 2.49 Mathutils.Quaternion(axis, angle) takes the angle in degrees
    pb = arm_obj.getPose().bones[bone_name]
    pb.quat = Mathutils.Quaternion(axis, degrees)
    pb.insertKey(arm_obj, frame, Object.Pose.ROT)


def key_loc(arm_obj, bone_name, frame, loc):
    pb = arm_obj.getPose().bones[bone_name]
    pb.loc = Mathutils.Vector(loc)
    pb.insertKey(arm_obj, frame, Object.Pose.LOC)


def key_size(arm_obj, bone_name, frame, size):
    pb = arm_obj.getPose().bones[bone_name]
    pb.size = Mathutils.Vector((size, size, size))
    pb.insertKey(arm_obj, frame, Object.Pose.SIZE)


def ensure_scene(scene, start, end, fps=30):
    ctx = scene.getRenderingContext()
    ctx.startFrame(start)
    ctx.endFrame(end)
    ctx.framesPerSec(fps)


def dump_channels(arm_obj, path):
    """Dump the armature action channels (curve name, points, extend) to JSON."""
    act = arm_obj.getAction()
    data = {}
    if act is not None:
        for cname, ipo in act.getAllChannelIpos().items():
            curves = {}
            for c in ipo:
                try:
                    cn = c.name
                except Exception:
                    cn = str(c)
                pts = [[round(bp.pt[0], 4), round(bp.pt[1], 6)]
                       for bp in c.bezierPoints]
                curves[cn] = {"extend": c.extend, "points": pts}
            data[cname] = curves
    with open(path, "w") as f:
        json.dump(data, f)


def dump_meta(arm_obj, path):
    ctx = Scene.GetCurrent().getRenderingContext()
    meta = {}
    if arm_obj is not None:
        meta["armature_name"] = arm_obj.name
        meta["bone_names"] = sorted(arm_obj.getData().bones.keys())
        act = arm_obj.getAction()
        meta["action"] = act.name if act is not None else None
        meta["channels"] = len(act.getAllChannelIpos()) if act is not None else 0
    meta["scene_start"] = ctx.startFrame()
    meta["scene_end"] = ctx.endFrame()
    meta["fps"] = ctx.framesPerSec()
    try:
        meta["anim_text"] = Blender.Text.Get("Anim").asLines()
    except NameError:
        meta["anim_text"] = None
    with open(path, "w") as f:
        json.dump(meta, f)


# --------------------------------------------------------------------------
# Cases
# --------------------------------------------------------------------------
def case_synthetic_basic():
    scene = Scene.GetCurrent()
    ensure_scene(scene, 1, 5)
    arm = build_rig(scene)
    new_action(arm, "Idle")
    for f, ang in [(1, 0.0), (3, 45.0), (5, 90.0)]:
        key_rot_axis(arm, "Bip01 Anim", f, (0, 0, 1), ang)
    for f, loc in [(1, (0, 0, 0)), (3, (0, 1, 0)), (5, (0, 2, 0))]:
        key_loc(arm, "Bip01 Anim", f, loc)
    select_only(arm)
    NifExport(**export_cfg(os.path.join(OUTDIR, "handtohandattackleft.nif")))


def case_synthetic_offset():
    scene = Scene.GetCurrent()
    ensure_scene(scene, 10, 14)
    arm = build_rig(scene)
    new_action(arm, "Idle")
    for f, ang in [(10, 0.0), (12, 45.0), (14, 90.0)]:
        key_rot_axis(arm, "Bip01 Anim", f, (0, 0, 1), ang)
    for f, loc in [(10, (0, 0, 0)), (12, (0, 1, 0)), (14, (0, 2, 0))]:
        key_loc(arm, "Bip01 Anim", f, loc)
    select_only(arm)
    NifExport(**export_cfg(os.path.join(OUTDIR, "idle.nif")))


def case_synthetic_clip():
    scene = Scene.GetCurrent()
    ensure_scene(scene, 1, 3)
    arm = build_rig(scene)
    new_action(arm, "Idle")
    key_rot_axis(arm, "Bip01 Anim", 1, (0, 0, 1), 0.0)
    key_rot_axis(arm, "Bip01 Anim", 5, (0, 0, 1), 40.0)
    select_only(arm)
    NifExport(**export_cfg(os.path.join(OUTDIR, "idle.nif")))


def case_synthetic_names():
    scene = Scene.GetCurrent()
    ensure_scene(scene, 1, 5)
    arm = build_rig(scene)
    new_action(arm, "Idle")
    key_rot_axis(arm, "Bip01 Anim", 1, (0, 0, 1), 0.0)
    key_rot_axis(arm, "Bip01 Anim", 5, (0, 0, 1), 30.0)
    select_only(arm)
    for fname in ("idle.nif", "handtohandidle.nif", "runforward.nif"):
        NifExport(**export_cfg(os.path.join(OUTDIR, fname)))


def case_synthetic_signscale():
    scene = Scene.GetCurrent()
    ensure_scene(scene, 1, 5)
    arm = build_rig(scene, scaled=True)
    new_action(arm, "Idle")
    for f, q in [(1, (1, 0, 0, 0)),
                 (3, (-1, 0, 0, 0)),
                 (5, (-0.7071068, 0, 0, -0.7071068))]:
        key_rot(arm, "Bip01 Anim", f, q)
    key_size(arm, "Bip01 Scaled", 1, 2.0)
    key_size(arm, "Bip01 ScaleAnim", 1, 1.0)
    key_size(arm, "Bip01 ScaleAnim", 5, 2.0)
    select_only(arm)
    NifExport(**export_cfg(os.path.join(OUTDIR, "idle.nif")))


def case_synthetic_oldheader():
    scene = Scene.GetCurrent()
    ensure_scene(scene, 1, 5)
    arm = build_rig(scene)
    new_action(arm, "Idle")
    key_rot_axis(arm, "Bip01 Anim", 1, (0, 0, 1), 0.0)
    key_rot_axis(arm, "Bip01 Anim", 5, (0, 0, 1), 30.0)
    select_only(arm)
    NifExport(**export_cfg(os.path.join(OUTDIR, "idle.nif"),
                           EXPORT_KF_OLD_HEADER=True))


def case_synthetic_batch():
    scene = Scene.GetCurrent()
    ensure_scene(scene, 1, 31)
    arm = build_rig(scene)
    a1 = new_action(arm, "Idle")
    key_rot_axis(arm, "Bip01 Anim", 1, (0, 0, 1), 0.0)
    key_rot_axis(arm, "Bip01 Anim", 31, (0, 0, 1), 20.0)
    new_action(arm, "AttackLeft_HandToHand")
    key_rot_axis(arm, "Bip01 Anim", 1, (0, 0, 1), 0.0)
    key_rot_axis(arm, "Bip01 Anim", 15, (0, 0, 1), 60.0)
    key_rot_axis(arm, "Bip01 Anim", 25, (0, 0, 1), 0.0)
    new_action(arm, "Forward")
    key_loc(arm, "Bip01 Anim", 1, (0, 0, 0))
    key_loc(arm, "Bip01 Anim", 21, (0, 5, 0))
    a1.setActive(arm)
    select_only(arm)
    NifExport(**export_cfg(os.path.join(OUTDIR, "anything.nif"),
                           EXPORT_ANIM_ALL_ACTIONS=True))


def case_synthetic_manager():
    scene = Scene.GetCurrent()
    ensure_scene(scene, 1, 31)
    arm = build_rig(scene)
    a1 = new_action(arm, "Idle")
    key_rot_axis(arm, "Bip01 Anim", 1, (0, 0, 1), 0.0)
    key_rot_axis(arm, "Bip01 Anim", 31, (0, 0, 1), 20.0)
    new_action(arm, "Open")
    key_rot_axis(arm, "Bip01 Anim", 1, (0, 0, 1), 0.0)
    key_rot_axis(arm, "Bip01 Anim", 15, (0, 0, 1), 30.0)
    a1.setActive(arm)
    select_only(arm)
    NifExport(**export_cfg(os.path.join(OUTDIR, "managertest.nif"),
                           EXPORT_ANIMATION=0,
                           EXPORT_ANIM_ALL_ACTIONS=True))


def case_synthetic_geometry_gate():
    scene = Scene.GetCurrent()
    ensure_scene(scene, 1, 5)
    arm = build_rig(scene)
    new_action(arm, "Idle")
    key_rot_axis(arm, "Bip01 Anim", 1, (0, 0, 1), 0.0)
    key_rot_axis(arm, "Bip01 Anim", 5, (0, 0, 1), 20.0)
    select_only(arm)
    NifExport(**export_cfg(os.path.join(OUTDIR, "skeleton.nif"),
                           EXPORT_ANIMATION=1))
    NifExport(**export_cfg(os.path.join(OUTDIR, "body.nif"),
                           EXPORT_ANIMATION=1))


def case_prepare_fixture():
    """Write skeleton.nif (geometry only, rest controllers) and idle.kf from
    the synthetic rig, for the import cases."""
    scene = Scene.GetCurrent()
    ensure_scene(scene, 1, 31)
    arm = build_rig(scene)
    new_action(arm, "Idle")
    for f, ang in [(1, 0.0), (16, 45.0), (31, 0.0)]:
        key_rot_axis(arm, "Bip01 Anim", f, (0, 0, 1), ang)
    for f, loc in [(1, (0, 0, 0)), (16, (0, 1, 0)), (31, (0, 0, 0))]:
        key_loc(arm, "Bip01 Anim", f, loc)
    select_only(arm)
    NifExport(**export_cfg(os.path.join(OUTDIR, "skeleton.nif"),
                           EXPORT_ANIMATION=1))
    NifExport(**export_cfg(os.path.join(OUTDIR, "idle.nif")))


def case_import_merged():
    skel = os.path.join(FIXTURE_DIR, "skeleton.nif")
    kf = os.path.join(FIXTURE_DIR, "idle.kf")
    cfg = import_cfg(skel, IMPORT_KEYFRAMEFILE=kf, IMPORT_ANIMATION=True,
                     IMPORT_BONEPRIORITIES=True)
    import_nif.NifImport(**cfg)
    arms = [o for o in Object.Get() if o.type == "Armature"]
    arm = arms[0] if arms else None
    dump_channels(arm, os.path.join(OUTDIR, "channels.json"))
    dump_meta(arm, os.path.join(OUTDIR, "meta.json"))


def case_import_direct():
    skel = os.path.join(FIXTURE_DIR, "skeleton.nif")
    kf = os.path.join(FIXTURE_DIR, "idle.kf")
    # 1) import the skeleton without animation
    cfg = import_cfg(skel, IMPORT_ANIMATION=False, IMPORT_KEYFRAMEFILE="")
    import_nif.NifImport(**cfg)
    arms = [o for o in Object.Get() if o.type == "Armature"]
    arm = arms[0] if arms else None
    if arm is not None:
        select_only(arm)
        # 2) direct .kf import onto the selected armature
        cfg2 = import_cfg(kf, IMPORT_ANIMATION=True,
                          IMPORT_BONEPRIORITIES=True)
        import_nif.NifImport(**cfg2)
        select_only(arm)
        # 3) export the animation again (round trip)
        reout = os.path.join(OUTDIR, "reexport")
        ensure_dir(reout)
        NifExport(**export_cfg(os.path.join(reout, "idle.nif")))
    dump_channels(arm, os.path.join(OUTDIR, "channels.json"))
    dump_meta(arm, os.path.join(OUTDIR, "meta.json"))


def case_creature_roundtrip():
    cfg = import_cfg(os.path.join(ASSETS, "skeleton.nif"),
                     IMPORT_KEYFRAMEFILE=os.path.join(ASSETS, "idle.kf"),
                     IMPORT_ANIMATION=True,
                     IMPORT_BONEPRIORITIES=True)
    import_nif.NifImport(**cfg)
    arms = [o for o in Object.Get() if o.type == "Armature"]
    arm = arms[0] if arms else None
    if arm is None:
        log("NO ARMATURE")
        sys.exit(2)
    select_only(arm)
    NifExport(**export_cfg(os.path.join(OUTDIR, "idle.nif")))


def case_creature_manager():
    cfg = import_cfg(os.path.join(ASSETS, "skeleton.nif"),
                     IMPORT_KEYFRAMEFILE=os.path.join(ASSETS, "idle.kf"),
                     IMPORT_ANIMATION=True,
                     IMPORT_BONEPRIORITIES=True)
    import_nif.NifImport(**cfg)
    arms = [o for o in Object.Get() if o.type == "Armature"]
    arm = arms[0] if arms else None
    if arm is None:
        log("NO ARMATURE")
        sys.exit(2)
    idle = arm.getAction()
    idle.name = "Idle"
    # add a second action to exercise multi-sequence manager export
    new_action(arm, "Open")
    key_rot_axis(arm, "Bip01", 1, (0, 0, 1), 0.0)
    key_rot_axis(arm, "Bip01", 15, (0, 0, 1), 10.0)
    idle.setActive(arm)
    select_only(arm)
    NifExport(**export_cfg(os.path.join(OUTDIR, "managertest.nif"),
                           EXPORT_ANIMATION=0,
                           EXPORT_ANIM_ALL_ACTIONS=True))


CASES = {
    "synthetic_basic": case_synthetic_basic,
    "synthetic_offset": case_synthetic_offset,
    "synthetic_clip": case_synthetic_clip,
    "synthetic_names": case_synthetic_names,
    "synthetic_signscale": case_synthetic_signscale,
    "synthetic_oldheader": case_synthetic_oldheader,
    "synthetic_batch": case_synthetic_batch,
    "synthetic_manager": case_synthetic_manager,
    "synthetic_geometry_gate": case_synthetic_geometry_gate,
    "prepare_fixture": case_prepare_fixture,
    "import_merged": case_import_merged,
    "import_direct": case_import_direct,
    "creature_roundtrip": case_creature_roundtrip,
    "creature_manager": case_creature_manager,
}

ensure_dir(OUTDIR)
CASES[CASE]()
log("CASE_OK " + CASE)
