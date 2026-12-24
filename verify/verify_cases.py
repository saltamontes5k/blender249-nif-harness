"""Verification of harness outputs using PyFFI 2.2.3 (Python 3).

Run from run_harness.py, or standalone:
    python verify_cases.py --out out --case synthetic_basic [--case ...]
"""
import argparse
import json
import math
import os
import sys
import time

NifFormat = None
FLT_MAX = 3.4028234663852886e+38
FLT_MIN = -FLT_MAX


def setup_pyffi(pyffi_path=None):
    """Import PyFFI, optionally from an explicit directory."""
    global NifFormat
    if pyffi_path:
        sys.path.insert(0, pyffi_path)
    if not hasattr(time, "clock"):
        time.clock = time.perf_counter
    from pyffi.formats.nif import NifFormat as _NF
    NifFormat = _NF
    return NifFormat


def read(path):
    d = NifFormat.Data()
    with open(path, "rb") as f:
        d.read(f)
    return d


def nm(x):
    if isinstance(x, bytes):
        return x.decode("latin1")
    return str(x)


def close(a, b, tol=1e-4):
    return abs(float(a) - float(b)) <= tol


def expect(errs, cond, msg):
    if not cond:
        errs.append(msg)


def seq_info(d):
    root = d.roots[0]
    return root


def seq_blocks(seq):
    """Return {node_name: (cb, interpolator, data)}."""
    out = {}
    for cb in seq.controlled_blocks:
        ip = cb.interpolator
        data = getattr(ip, "data", None) if ip is not None else None
        out[nm(cb.get_node_name())] = (cb, ip, data)
    return out


def seq_textkeys(seq):
    tk = seq.text_keys
    if not tk:
        return []
    return [(round(float(k.time), 5), nm(k.value)) for k in tk.text_keys]


def data_key_counts(data):
    return (len(data.quaternion_keys), len(data.translations.keys),
            len(data.scales.keys))


def check_quats(errs, label, quat_keys, unit=True):
    prev = None
    for i, k in enumerate(quat_keys):
        q = (k.value.w, k.value.x, k.value.y, k.value.z)
        if unit:
            norm = math.sqrt(sum(v * v for v in q))
            expect(errs, abs(norm - 1.0) < 1e-3,
                   "%s quat[%i] not unit: norm %g" % (label, i, norm))
        if prev is not None:
            dot = sum(prev[j] * q[j] for j in range(4))
            expect(errs, dot >= -1e-5,
                   "%s quat[%i] sign flip (dot=%g)" % (label, i, dot))
        prev = q


def check_kf_basic(errs, path, name, cycle, stop, start=0.0,
                   version=0x14000005, user_version=11, user_version2=11,
                   target="Bip01", block_names=None, priorities=None,
                   key_time_step=None, animated=None, static=None,
                   check_textkeys=True, stop_tol=1e-4):
    if not os.path.isfile(path):
        errs.append("missing file %s" % path)
        return
    d = read(path)
    expect(errs, d.version == version,
           "%s version 0x%08X != 0x%08X" % (os.path.basename(path), d.version, version))
    expect(errs, d.user_version == user_version,
           "%s user_version %s != %s" % (os.path.basename(path), d.user_version, user_version))
    uv2 = getattr(d, "user_version_2", None)
    expect(errs, uv2 == user_version2,
           "%s user_version_2 %s != %s" % (os.path.basename(path), uv2, user_version2))
    seq = d.roots[0]
    expect(errs, isinstance(seq, NifFormat.NiControllerSequence),
           "%s root is %s" % (os.path.basename(path), type(seq).__name__))
    if not isinstance(seq, NifFormat.NiControllerSequence):
        return
    expect(errs, nm(seq.name) == name, "%s name %r != %r" % (os.path.basename(path), nm(seq.name), name))
    expect(errs, seq.cycle_type == cycle, "%s cycle %s != %s" % (os.path.basename(path), seq.cycle_type, cycle))
    expect(errs, close(seq.start_time, start), "%s start %s != %s" % (os.path.basename(path), seq.start_time, start))
    expect(errs, close(seq.stop_time, stop, stop_tol),
           "%s stop %s != %s" % (os.path.basename(path), seq.stop_time, stop))
    expect(errs, nm(seq.target_name) == target,
           "%s target %r != %r" % (os.path.basename(path), nm(seq.target_name), target))
    expect(errs, seq.manager is None, "%s manager should be None" % os.path.basename(path))
    expect(errs, getattr(seq, "unknown_int_1", None) == 1,
           "%s unknown_int_1 %s != 1" % (os.path.basename(path), getattr(seq, "unknown_int_1", None)))
    expect(errs, close(seq.weight, 1.0), "%s weight %s != 1" % (os.path.basename(path), seq.weight))
    expect(errs, seq.string_palette is not None, "%s missing string palette" % os.path.basename(path))
    tks = seq_textkeys(seq)
    if check_textkeys:
        expect(errs, len(tks) >= 2 and tks[0] == (0.0, "start"),
               "%s text keys start wrong: %r" % (os.path.basename(path), tks[:3]))
        expect(errs, tks and tks[-1][1] == "end" and close(tks[-1][0], stop, 1e-4),
               "%s text keys end wrong: %r" % (os.path.basename(path), tks[-3:]))
    blocks = seq_blocks(seq)
    expect(errs, len(blocks) == seq.num_controlled_blocks,
           "%s controlled block name collision" % os.path.basename(path))
    if block_names is not None:
        expect(errs, set(blocks) == set(block_names),
               "%s blocks %r != %r" % (os.path.basename(path), sorted(blocks), sorted(block_names)))
    for bname, (cb, ip, data) in blocks.items():
        expect(errs, ip is not None, "%s/%s interpolator None" % (os.path.basename(path), bname))
        expect(errs, data is not None, "%s/%s interpolator data None" % (os.path.basename(path), bname))
        if nm(cb.get_controller_type()) != "NiTransformController":
            errs.append("%s/%s controller type %r" % (os.path.basename(path), bname, cb.get_controller_type()))
        if priorities is not None:
            expect(errs, cb.priority == priorities,
                   "%s/%s priority %s != %s" % (os.path.basename(path), bname, cb.priority, priorities))
        if data is None:
            continue
        expect(errs, isinstance(data, NifFormat.NiTransformData),
               "%s/%s data type %s" % (os.path.basename(path), bname, type(data).__name__))
        nq, nt, ns = data_key_counts(data)
        expect(errs, nq == nt == ns and nq > 0,
               "%s/%s channel key counts q/t/s %d/%d/%d" % (os.path.basename(path), bname, nq, nt, ns))
        if nq:
            check_quats(errs, "%s/%s" % (os.path.basename(path), bname), data.quaternion_keys)
        if key_time_step is not None and nq and (animated is None or bname in animated):
            times = [k.time for k in data.quaternion_keys]
            for i, t in enumerate(times):
                expect(errs, close(t, i * key_time_step, 1e-3),
                       "%s/%s key %d time %g != %g" % (os.path.basename(path), bname, i, t, i * key_time_step))
    if animated:
        for bname, count in animated.items():
            if bname not in blocks:
                errs.append("%s missing animated block %s" % (os.path.basename(path), bname))
                continue
            cb, ip, data = blocks[bname]
            if data is not None:
                expect(errs, data_key_counts(data)[0] == count,
                       "%s/%s key count %s != %s" % (os.path.basename(path), bname, data_key_counts(data)[0], count))
    if static:
        for bname in static:
            if bname not in blocks:
                errs.append("%s missing static block %s" % (os.path.basename(path), bname))
                continue
            cb, ip, data = blocks[bname]
            if data is not None:
                expect(errs, data_key_counts(data)[0] == 2,
                       "%s/%s static key count %s != 2" % (os.path.basename(path), bname, data_key_counts(data)[0]))
                if len(data.translations.keys) == 2:
                    expect(errs, close(data.translations.keys[0].value.x,
                                       data.translations.keys[1].value.x),
                           "%s/%s static translation keys differ" % (os.path.basename(path), bname))
    return seq


# --------------------------------------------------------------------------
# Case verifiers.  Each takes (out_root, repo, assets) and returns errors list.
# --------------------------------------------------------------------------
def v_synthetic_basic(out, repo, assets):
    errs = []
    seq = check_kf_basic(errs, os.path.join(out, "handtohandattackleft.kf"),
                         "AttackLeft_HandToHand", 2, 4.0 / 30.0,
                         block_names=["Bip01", "Bip01 Anim", "Bip01 Static"],
                         priorities=30, key_time_step=1.0 / 30.0,
                         animated={"Bip01 Anim": 5},
                         static=["Bip01", "Bip01 Static"])
    if seq is not None:
        blocks = seq_blocks(seq)
        if "Bip01 Anim" in blocks and blocks["Bip01 Anim"][2] is not None:
            qk = blocks["Bip01 Anim"][2].quaternion_keys
            q0 = qk[0].value
            q1 = qk[-1].value
            dot = abs(q0.w * q1.w + q0.x * q1.x + q0.y * q1.y + q0.z * q1.z)
            dot = max(-1.0, min(1.0, dot))
            angle = 2.0 * math.acos(dot)
            expect(errs, abs(angle - math.radians(90.0)) < math.radians(2.0),
                   "Bip01 Anim rotation change %g deg != 90" % math.degrees(angle))
    return errs


def v_synthetic_offset(out, repo, assets):
    errs = []
    check_kf_basic(errs, os.path.join(out, "idle.kf"), "Idle", 0, 4.0 / 30.0,
                   block_names=["Bip01", "Bip01 Anim", "Bip01 Static"],
                   priorities=30, key_time_step=1.0 / 30.0,
                   animated={"Bip01 Anim": 5},
                   static=["Bip01", "Bip01 Static"])
    return errs


def v_synthetic_clip(out, repo, assets):
    errs = []
    check_kf_basic(errs, os.path.join(out, "idle.kf"), "Idle", 0, 2.0 / 30.0,
                   block_names=["Bip01", "Bip01 Anim", "Bip01 Static"],
                   priorities=30, key_time_step=1.0 / 30.0,
                   animated={"Bip01 Anim": 3},
                   static=["Bip01", "Bip01 Static"])
    return errs


def v_synthetic_names(out, repo, assets):
    errs = []
    for fname, name in (("idle.kf", "Idle"),
                        ("handtohandidle.kf", "Idle_HandToHand"),
                        ("runforward.kf", "FastForward")):
        check_kf_basic(errs, os.path.join(out, fname), name, 0, 4.0 / 30.0,
                       block_names=["Bip01", "Bip01 Anim", "Bip01 Static"],
                       priorities=30,
                       animated={"Bip01 Anim": 5})
    return errs


def v_synthetic_signscale(out, repo, assets):
    errs = []
    seq = check_kf_basic(errs, os.path.join(out, "idle.kf"), "Idle", 0,
                         4.0 / 30.0,
                         block_names=["Bip01", "Bip01 Anim", "Bip01 Scaled",
                                      "Bip01 ScaleAnim", "Bip01 Static"],
                         priorities=30,
                         animated={"Bip01 Anim": 5, "Bip01 ScaleAnim": 5},
                         static=["Bip01", "Bip01 Static"])
    if seq is None:
        return errs
    blocks = seq_blocks(seq)
    d = blocks["Bip01 Scaled"][2]
    if d is None:
        errs.append("Bip01 Scaled has no data (single constant scale key lost)")
    else:
        vals = [k.value for k in d.scales.keys]
        expect(errs, len(vals) >= 2 and all(close(v, 2.0, 1e-3) for v in vals),
               "Bip01 Scaled scale keys %r != constant 2.0" % vals)
    d = blocks["Bip01 ScaleAnim"][2]
    if d is not None:
        vals = [k.value for k in d.scales.keys]
        expect(errs, len(vals) == 5 and close(vals[0], 1.0, 1e-3) and close(vals[-1], 2.0, 1e-3),
               "Bip01 ScaleAnim scale keys %r" % vals)
    return errs


def v_synthetic_oldheader(out, repo, assets):
    errs = []
    check_kf_basic(errs, os.path.join(out, "idle.kf"), "Idle", 0,
                   4.0 / 30.0, version=0x14000004, user_version=10,
                   user_version2=11,
                   block_names=["Bip01", "Bip01 Anim", "Bip01 Static"],
                   priorities=30, animated={"Bip01 Anim": 5})
    return errs


def v_synthetic_batch(out, repo, assets):
    errs = []
    files = [
        ("idle.kf", "Idle", 0, 30.0 / 30.0, {"Bip01 Anim": 31}),
        ("handtohandattackleft.kf", "AttackLeft_HandToHand", 2, 24.0 / 30.0,
         {"Bip01 Anim": 25}),
        ("forward.kf", "Forward", 0, 20.0 / 30.0, {"Bip01 Anim": 21}),
    ]
    for fname, name, cycle, stop, anim in files:
        check_kf_basic(errs, os.path.join(out, fname), name, cycle, stop,
                       block_names=["Bip01", "Bip01 Anim", "Bip01 Static"],
                       priorities=30, animated=anim,
                       static=["Bip01", "Bip01 Static"])
    return errs


def _verify_manager(errs, path, exp_seq_names, exp_stops, exp_cycles,
                    exp_blocks, exp_extra_targets, exp_palette_objs,
                    expected_keys_fn, exp_priority=0):
    """expected_keys_fn(seq_name, block_name) -> expected key count."""
    if not os.path.isfile(path):
        errs.append("missing file %s" % path)
        return
    base = os.path.basename(path)
    d = read(path)
    expect(errs, d.version == 0x14000005, "%s version 0x%08X" % (base, d.version))
    root = d.roots[0]
    expect(errs, isinstance(root, NifFormat.NiNode), "%s root not NiNode" % base)
    ctrls = root.get_controllers()
    expect(errs, len(ctrls) >= 1 and isinstance(ctrls[0], NifFormat.NiControllerManager),
           "%s root controller chain does not start with NiControllerManager" % base)
    if not ctrls or not isinstance(ctrls[0], NifFormat.NiControllerManager):
        return
    mgr = ctrls[0]
    expect(errs, mgr.flags == 12, "%s manager flags %s != 12" % (base, mgr.flags))
    expect(errs, close(mgr.frequency, 1.0), "%s manager frequency %s" % (base, mgr.frequency))
    expect(errs, close(mgr.phase, 0.0), "%s manager phase %s" % (base, mgr.phase))
    expect(errs, mgr.start_time == FLT_MAX or close(mgr.start_time, FLT_MAX, 1e30),
           "%s manager start_time %s" % (base, mgr.start_time))
    expect(errs, mgr.stop_time == FLT_MIN or close(mgr.stop_time, FLT_MIN, 1e30),
           "%s manager stop_time %s" % (base, mgr.stop_time))
    expect(errs, mgr.target is root, "%s manager target is not root" % base)
    expect(errs, mgr.cumulative is False, "%s manager cumulative %s" % (base, mgr.cumulative))
    mtc = mgr.next_controller
    expect(errs, isinstance(mtc, NifFormat.NiMultiTargetTransformController),
           "%s manager next_controller %s" % (base, type(mtc).__name__ if mtc else None))
    if not isinstance(mtc, NifFormat.NiMultiTargetTransformController):
        return
    expect(errs, mtc.flags == 44, "%s MTTC flags %s != 44" % (base, mtc.flags))
    expect(errs, close(mtc.frequency, 1.0) and close(mtc.phase, 0.0),
           "%s MTTC frequency/phase %s/%s" % (base, mtc.frequency, mtc.phase))
    expect(errs, mtc.target is root, "%s MTTC target is not root" % base)
    expect(errs, mtc.next_controller is None, "%s MTTC next_controller not None" % base)
    extra = list(mtc.extra_targets)
    expect(errs, len(extra) == mtc.num_extra_targets == exp_extra_targets,
           "%s MTTC extra targets %d (num %d) != %d" % (base, len(extra), mtc.num_extra_targets, exp_extra_targets))
    expect(errs, root in extra, "%s MTTC extra targets lack root" % base)
    seqs = list(mgr.controller_sequences)
    expect(errs, len(seqs) == mgr.num_controller_sequences == len(exp_seq_names),
           "%s sequences count %d (num %d) != %d" % (base, len(seqs), mgr.num_controller_sequences, len(exp_seq_names)))
    names = [nm(s.name) for s in seqs]
    expect(errs, names == exp_seq_names, "%s sequence names %r != %r" % (base, names, exp_seq_names))
    # shared string palette and object palette
    pal = mgr.object_palette
    expect(errs, isinstance(pal, NifFormat.NiDefaultAVObjectPalette),
           "%s object_palette %s" % (base, type(pal).__name__ if pal else None))
    shared_pal = None
    if isinstance(pal, NifFormat.NiDefaultAVObjectPalette):
        objs = list(pal.objs)
        expect(errs, len(objs) == pal.num_objs == exp_palette_objs,
               "%s object palette count %d (num %d) != %d" % (base, len(objs), pal.num_objs, exp_palette_objs))
        onames = set(nm(o.name) for o in objs)
        expect(errs, "Scene Root" in onames and "Bip01" in onames,
               "%s object palette names %r" % (base, sorted(onames)[:8]))
        expect(errs, any(o.av_object is root for o in objs),
               "%s object palette missing root block" % base)
    bsx = None
    for e in root.get_extra_datas():
        if isinstance(e, NifFormat.BSXFlags):
            bsx = e
            break
    expect(errs, bsx is not None and (bsx.integer_data & 1) == 1,
           "%s BSXFlags missing animated bit (bsx=%s)" % (base, bsx.integer_data if bsx else None))
    tk_count = sum(1 for b in d.blocks if isinstance(b, NifFormat.NiTextKeyExtraData))
    expect(errs, tk_count == len(exp_seq_names),
           "%s NiTextKeyExtraData count %d != %d" % (base, tk_count, len(exp_seq_names)))
    for idx, seq in enumerate(seqs):
        sn = nm(seq.name)
        label = "%s/seq %s" % (base, sn)
        expect(errs, isinstance(seq, NifFormat.NiControllerSequence), "%s not NiControllerSequence" % label)
        expect(errs, seq.manager is mgr, "%s manager link wrong" % label)
        expect(errs, nm(seq.target_name) == "Bip01", "%s target %r" % (label, nm(seq.target_name)))
        expect(errs, close(seq.weight, 1.0) and close(seq.frequency, 1.0),
               "%s weight/freq" % label)
        expect(errs, getattr(seq, "unknown_int_1", None) == 1, "%s unknown_int_1" % label)
        expect(errs, close(seq.start_time, 0.0), "%s start %s" % (label, seq.start_time))
        expect(errs, seq.cycle_type == exp_cycles[idx], "%s cycle %s != %s" % (label, seq.cycle_type, exp_cycles[idx]))
        expect(errs, close(seq.stop_time, exp_stops[idx], 1e-4),
               "%s stop %s != %s" % (label, seq.stop_time, exp_stops[idx]))
        tks = seq_textkeys(seq)
        expect(errs, len(tks) >= 2 and tks[0] == (0.0, "start") and tks[-1][1] == "end"
               and close(tks[-1][0], exp_stops[idx], 1e-4),
               "%s text keys %r" % (label, tks[:4]))
        if shared_pal is None:
            shared_pal = seq.string_palette
        expect(errs, seq.string_palette is not None and seq.string_palette is shared_pal,
               "%s string_palette not shared" % label)
        if shared_pal is not None and shared_pal.palette is not None:
            raw = shared_pal.palette.palette
            expect(errs, isinstance(raw, bytes) and b"Bip01" in raw and b"NiTransformController" in raw,
                   "%s string palette content invalid" % label)
        expect(errs, seq.num_controlled_blocks == len(seq.controlled_blocks) == exp_blocks,
               "%s controlled blocks %d (num %d) != %d" % (label, len(seq.controlled_blocks), seq.num_controlled_blocks, exp_blocks))
        expect(errs, len(seq.controlled_blocks) == len(seq_blocks(seq)),
               "%s duplicate controlled block node names" % label)
        for cb in seq.controlled_blocks:
            bname = nm(cb.get_node_name())
            sub = "%s/%s" % (label, bname)
            expect(errs, cb.controller is mtc, "%s controller is not MTTC" % sub)
            exp_pr = exp_priority(sn, bname) if callable(exp_priority) else exp_priority
            expect(errs, cb.priority == exp_pr, "%s priority %s != %s" % (sub, cb.priority, exp_pr))
            expect(errs, cb.string_palette is shared_pal, "%s string_palette not shared" % sub)
            expect(errs, nm(cb.get_controller_type()) == "NiTransformController",
                   "%s controller type %r" % (sub, cb.get_controller_type()))
            ip = cb.interpolator
            expect(errs, isinstance(ip, NifFormat.NiTransformInterpolator),
                   "%s interpolator %s" % (sub, type(ip).__name__ if ip else None))
            data = getattr(ip, "data", None)
            expect(errs, isinstance(data, NifFormat.NiTransformData),
                   "%s interpolator data missing/None" % sub)
            if data is None:
                continue
            nq, nt, ns = data_key_counts(data)
            expect(errs, nq == nt == ns and nq > 0,
                   "%s key counts q/t/s %d/%d/%d" % (sub, nq, nt, ns))
            expect(errs, getattr(data, "num_rotation_keys", None) == nq or getattr(data, "num_rotation_keys", None) == 1,
                   "%s num_rotation_keys %s vs %d" % (sub, getattr(data, "num_rotation_keys", None), nq))
            if nq:
                check_quats(errs, sub, data.quaternion_keys)
            exp_keys = expected_keys_fn(sn, bname)
            expect(errs, nq == exp_keys,
                   "%s key count %d != %d" % (sub, nq, exp_keys))
    return mgr


def v_synthetic_manager(out, repo, assets):
    errs = []
    def expected_keys(sn, bname):
        if bname != "Bip01 Anim":
            return 2
        return 31 if sn == "Idle" else 15
    _verify_manager(errs, os.path.join(out, "managertest.nif"),
                    ["Idle", "Open"], [1.0, 14.0 / 30.0], [0, 2],
                    3, 4, 4, expected_keys)
    return errs


def v_synthetic_geometry_gate(out, repo, assets):
    errs = []
    skel = os.path.join(out, "skeleton.nif")
    body = os.path.join(out, "body.nif")
    for p in (skel, body):
        if not os.path.isfile(p):
            errs.append("missing file %s" % p)
            return errs
    d = read(skel)
    ctrls = [b for b in d.blocks if isinstance(b, NifFormat.NiTransformController)]
    interps = [b for b in d.blocks if isinstance(b, NifFormat.NiTransformInterpolator)]
    expect(errs, len(ctrls) == 3, "skeleton.nif has %d transform controllers, expected 3" % len(ctrls))
    expect(errs, len(interps) == 3, "skeleton.nif has %d transform interpolators, expected 3" % len(interps))
    for c in ctrls:
        expect(errs, c.flags == 12 and close(c.frequency, 1.0) and close(c.phase, 0.0),
               "skeleton.nif controller flags/freq/phase %s/%s/%s" % (c.flags, c.frequency, c.phase))
        expect(errs, c.start_time == FLT_MAX or close(c.start_time, FLT_MAX, 1e30),
               "skeleton.nif controller start_time %s" % c.start_time)
        expect(errs, c.stop_time == FLT_MIN or close(c.stop_time, FLT_MIN, 1e30),
               "skeleton.nif controller stop_time %s" % c.stop_time)
    for ip in interps:
        expect(errs, getattr(ip, "data", None) is None,
               "skeleton.nif default interpolator should have no data")
    d = read(body)
    expect(errs, not any(isinstance(b, NifFormat.NiTransformController) for b in d.blocks),
           "body.nif (geometry-only body part) has transform controllers")
    expect(errs, not any(isinstance(b, NifFormat.NiTransformInterpolator) for b in d.blocks),
           "body.nif (geometry-only body part) has transform interpolators")
    return errs


def v_prepare_fixture(out, repo, assets):
    errs = []
    check_kf_basic(errs, os.path.join(out, "idle.kf"), "Idle", 0, 30.0 / 30.0,
                   block_names=["Bip01", "Bip01 Anim", "Bip01 Static"],
                   priorities=30, key_time_step=1.0 / 30.0,
                   animated={"Bip01 Anim": 31},
                   static=["Bip01", "Bip01 Static"])
    if not os.path.isfile(os.path.join(out, "skeleton.nif")):
        errs.append("missing skeleton.nif fixture")
    return errs


def _load_json(path, errs):
    if not os.path.isfile(path):
        errs.append("missing %s" % path)
        return None
    with open(path, "r") as f:
        return json.load(f)


def v_import_merged(out, repo, assets):
    errs = []
    mm = _load_json(os.path.join(out, "meta.json"), errs)
    mc = _load_json(os.path.join(out, "channels.json"), errs)
    if mm:
        expect(errs, mm.get("armature_name") is not None, "import_merged: no armature")
        expect(errs, mm.get("channels") == 3, "import_merged: channels %r != 3" % mm.get("channels"))
        expect(errs, mm.get("fps") == 30, "import_merged: fps %r != 30" % mm.get("fps"))
        expect(errs, mm.get("scene_start") == 1 and mm.get("scene_end") == 31,
               "import_merged: scene range %r..%r != 1..31" % (mm.get("scene_start"), mm.get("scene_end")))
        expect(errs, mm.get("anim_text") and mm["anim_text"][0].startswith("1/start"),
               "import_merged: Anim buffer %r" % (mm.get("anim_text"),))
    return errs


def v_import_direct(out, repo, assets):
    """Verify import_direct against import_merged (same out root)."""
    errs = []
    mm = _load_json(os.path.join(out, "import_merged", "meta.json"), errs)
    dm = _load_json(os.path.join(out, "import_direct", "meta.json"), errs)
    mc = _load_json(os.path.join(out, "import_merged", "channels.json"), errs)
    dc = _load_json(os.path.join(out, "import_direct", "channels.json"), errs)
    if dm:
        expect(errs, dm.get("armature_name") is not None, "import_direct: no armature")
        expect(errs, dm.get("channels") == 3, "import_direct: channels %r != 3" % dm.get("channels"))
        expect(errs, dm.get("fps") == 30, "import_direct: fps %r != 30" % dm.get("fps"))
        expect(errs, dm.get("scene_start") == 1 and dm.get("scene_end") == 31,
               "import_direct: scene range %r..%r != 1..31" % (dm.get("scene_start"), dm.get("scene_end")))
        expect(errs, dm.get("action") is not None, "import_direct: no action")
    if mc is not None and dc is not None:
        expect(errs, set(mc) == set(dc), "channel sets differ: %r vs %r" % (sorted(mc), sorted(dc)))
        maxdiff = 0.0
        npts = 0
        for ch in sorted(set(mc) & set(dc)):
            ca, cb = mc[ch], dc[ch]
            if set(ca) != set(cb):
                errs.append("%s curve names differ: %r vs %r" % (ch, sorted(ca), sorted(cb)))
                continue
            for cn in ca:
                pa, pb = ca[cn]["points"], cb[cn]["points"]
                if ca[cn].get("extend") != cb[cn].get("extend"):
                    errs.append("%s/%s extend mode %r != %r" % (ch, cn, ca[cn].get("extend"), cb[cn].get("extend")))
                if len(pa) != len(pb):
                    errs.append("%s/%s point count %d != %d" % (ch, cn, len(pa), len(pb)))
                    continue
                for (fa, va), (fb, vb) in zip(pa, pb):
                    npts += 1
                    if abs(fa - fb) > 1e-3:
                        errs.append("%s/%s frame %s != %s" % (ch, cn, fa, fb))
                        break
                    maxdiff = max(maxdiff, abs(va - vb))
        expect(errs, npts > 300, "too few channel points compared: %d" % npts)
        expect(errs, maxdiff < 5e-4, "direct vs merged import channel max diff %g" % maxdiff)
    # round-trip: re-exported KF from the directly imported action
    re_kf = os.path.join(out, "import_direct", "reexport", "idle.kf")
    orig_kf = os.path.join(out, "fixture", "idle.kf")
    seq_re = check_kf_basic(errs, re_kf, "Idle", 0, 1.0,
                            block_names=["Bip01", "Bip01 Anim", "Bip01 Static"],
                            priorities=30, animated={"Bip01 Anim": 31})
    if seq_re is not None and os.path.isfile(orig_kf):
        errs.extend(compare_reexport(orig_kf, re_kf, label="direct reexport vs fixture"))
    return errs


def _const_quat(data):
    q0 = data.quaternion_keys[0].value
    for k in data.quaternion_keys[1:]:
        if sum((a - b) ** 2 for a, b in zip(
                (q0.w, q0.x, q0.y, q0.z),
                (k.value.w, k.value.x, k.value.y, k.value.z))) > 1e-8:
            return False
    return True


def compare_reexport(orig_path, new_path, label="", min_blocks=0):
    """Compare an imported-then-re-exported KF with the original: blocks that
    were already per-frame sampled must match key-by-key; blocks that had only
    constant start/end keys in the original may have been resampled to every
    frame with constant values."""
    errs = []
    da = read(orig_path)
    db = read(new_path)
    sa, sb = da.roots[0], db.roots[0]
    expect(errs, nm(sa.name) == nm(sb.name), "%s: name %r != %r" % (label, nm(sa.name), nm(sb.name)))
    expect(errs, sa.cycle_type == sb.cycle_type, "%s: cycle %s != %s" % (label, sa.cycle_type, sb.cycle_type))
    expect(errs, close(sa.start_time, sb.start_time, 1e-4), "%s: start" % label)
    expect(errs, close(sa.stop_time, sb.stop_time, 1e-4), "%s: stop" % label)
    expect(errs, seq_textkeys(sa) == seq_textkeys(sb), "%s: text keys" % label)
    ba, bb = seq_blocks(sa), seq_blocks(sb)
    expect(errs, set(ba) <= set(bb), "%s: exported KF missing blocks %r"
           % (label, sorted(set(ba) - set(bb))))
    compared = 0
    for name in sorted(set(ba) & set(bb)):
        ta = ba[name][2]
        tb = bb[name][2]
        compared += 1
        if ta is None or tb is None:
            errs.append("%s/%s missing data" % (label, name))
            continue
        nqa = len(ta.quaternion_keys)
        nqb = len(tb.quaternion_keys)
        if nqa == nqb:
            # numeric comparison (quat sign-invariant)
            for a, b in zip(ta.quaternion_keys, tb.quaternion_keys):
                if abs(a.time - b.time) > 1e-3:
                    errs.append("%s/%s quat time %g != %g" % (label, name, b.time, a.time))
                    break
                va = (a.value.w, a.value.x, a.value.y, a.value.z)
                vb = (b.value.w, b.value.x, b.value.y, b.value.z)
                dd = min(math.sqrt(sum((va[j] - vb[j]) ** 2 for j in range(4))),
                         math.sqrt(sum((va[j] + vb[j]) ** 2 for j in range(4))))
                if dd > 1e-3:
                    errs.append("%s/%s quat diff %g" % (label, name, dd))
                    break
            for a, b in zip(ta.translations.keys, tb.translations.keys):
                if (abs(a.value.x - b.value.x) > 1e-3 or abs(a.value.y - b.value.y) > 1e-3
                        or abs(a.value.z - b.value.z) > 1e-3):
                    errs.append("%s/%s translation differs" % (label, name))
                    break
            for a, b in zip(ta.scales.keys, tb.scales.keys):
                if abs(a.value - b.value) > 1e-3:
                    errs.append("%s/%s scale differs" % (label, name))
                    break
        elif nqa == 2 and nqb > 2:
            # constant block resampled to every frame: values must stay constant
            if not _const_quat(ta) or not _const_quat(tb):
                errs.append("%s/%s resampled block is not constant" % (label, name))
                continue
            qa = ta.quaternion_keys[0].value
            qb = tb.quaternion_keys[0].value
            dd = min(math.sqrt(sum((a - b) ** 2 for a, b in zip(
                         (qa.w, qa.x, qa.y, qa.z), (qb.w, qb.x, qb.y, qb.z)))),
                     math.sqrt(sum((a + b) ** 2 for a, b in zip(
                         (qa.w, qa.x, qa.y, qa.z), (qb.w, qb.x, qb.y, qb.z)))))
            if dd > 1e-3:
                errs.append("%s/%s constant quat changed %g" % (label, name, dd))
            ta_x = ta.translations.keys[0].value
            for k in tb.translations.keys:
                if (abs(k.value.x - ta_x.x) > 1e-3 or abs(k.value.y - ta_x.y) > 1e-3
                        or abs(k.value.z - ta_x.z) > 1e-3):
                    errs.append("%s/%s constant translation changed" % (label, name))
                    break
            ta_s = ta.scales.keys[0].value
            for k in tb.scales.keys:
                if abs(k.value - ta_s) > 1e-3:
                    errs.append("%s/%s constant scale changed" % (label, name))
                    break
            for i, k in enumerate(tb.quaternion_keys):
                exp_t = i * sb.stop_time / float(nqb - 1)
                if abs(k.time - exp_t) > 1e-3:
                    errs.append("%s/%s resampled time %g != %g" % (label, name, k.time, exp_t))
                    break
        else:
            errs.append("%s/%s key count %d vs %d not comparable" % (label, name, nqb, nqa))
    expect(errs, compared >= min_blocks, "%s: compared %d blocks < %d" % (label, compared, min_blocks))
    return errs


def compare_kfs(path_a, path_b, label="", min_blocks=1, check_structure=True):
    """Numeric comparison of two KFs by controlled block name (original may
    have B-spline or interpolator-only blocks)."""
    errs = []
    da = read(path_a)
    db = read(path_b)
    sa = da.roots[0]
    sb = db.roots[0]
    if check_structure:
        expect(errs, nm(sa.name) == nm(sb.name), "%s: name %r != %r" % (label, nm(sa.name), nm(sb.name)))
        expect(errs, sa.cycle_type == sb.cycle_type, "%s: cycle %s != %s" % (label, sa.cycle_type, sb.cycle_type))
        expect(errs, close(sa.start_time, sb.start_time, 1e-4), "%s: start %s != %s" % (label, sa.start_time, sb.start_time))
        expect(errs, close(sa.stop_time, sb.stop_time, 1e-4), "%s: stop %s != %s" % (label, sa.stop_time, sb.stop_time))
        expect(errs, nm(sa.target_name) == nm(sb.target_name), "%s: target %r != %r" % (label, nm(sa.target_name), nm(sb.target_name)))
        expect(errs, seq_textkeys(sa) == seq_textkeys(sb), "%s: text keys %r != %r" % (label, seq_textkeys(sa), seq_textkeys(sb)))
    ba = seq_blocks(sa)
    bb = seq_blocks(sb)
    expect(errs, set(ba) <= set(bb), "%s: exported KF missing blocks %r" % (label, sorted(set(ba) - set(bb))))
    compared = 0
    maxq = maxt = maxs = 0.0
    for name in sorted(set(ba) & set(bb)):
        cba, ipa, ta = ba[name]
        cbb, ipb, tb = bb[name]
        if tb is None:
            errs.append("%s/%s exported block has no data" % (label, name))
            continue
        if ta is None or not hasattr(ta, "quaternion_keys"):
            continue
        qa = ta.quaternion_keys
        qb = tb.quaternion_keys
        if len(qa) != len(qb):
            errs.append("%s/%s quat key count %d != %d" % (label, name, len(qb), len(qa)))
            continue
        for i, (a, b) in enumerate(zip(qa, qb)):
            if abs(a.time - b.time) > 1e-3:
                errs.append("%s/%s quat key %d time %g != %g" % (label, name, i, b.time, a.time))
                break
            va = (a.value.w, a.value.x, a.value.y, a.value.z)
            vb = (b.value.w, b.value.x, b.value.y, b.value.z)
            d1 = math.sqrt(sum((va[j] - vb[j]) ** 2 for j in range(4)))
            d2 = math.sqrt(sum((va[j] + vb[j]) ** 2 for j in range(4)))
            dd = min(d1, d2)
            maxq = max(maxq, dd)
        tla, tlb = ta.translations.keys, tb.translations.keys
        if len(tla) != len(tlb):
            errs.append("%s/%s translation key count %d != %d" % (label, name, len(tlb), len(tla)))
        else:
            for i, (a, b) in enumerate(zip(tla, tlb)):
                if abs(a.time - b.time) > 1e-3:
                    errs.append("%s/%s trans key %d time %g != %g" % (label, name, i, b.time, a.time))
                    break
                dd = max(abs(a.value.x - b.value.x), abs(a.value.y - b.value.y), abs(a.value.z - b.value.z))
                maxt = max(maxt, dd)
        sla, slb = ta.scales.keys, tb.scales.keys
        if len(sla) != len(slb):
            errs.append("%s/%s scale key count %d != %d" % (label, name, len(slb), len(sla)))
        else:
            for a, b in zip(sla, slb):
                maxs = max(maxs, abs(a.value - b.value))
        compared += 1
    expect(errs, compared >= min_blocks, "%s: compared %d blocks < %d" % (label, compared, min_blocks))
    expect(errs, maxq < 1e-3, "%s: max quat diff %g" % (label, maxq))
    expect(errs, maxt < 1e-3, "%s: max translation diff %g" % (label, maxt))
    expect(errs, maxs < 1e-3, "%s: max scale diff %g" % (label, maxs))
    return errs


def v_creature_roundtrip(out, repo, assets):
    errs = []
    orig = os.path.join(assets, "idle.kf")
    outkf = os.path.join(out, "idle.kf")
    seq = check_kf_basic(errs, outkf, "Idle", 0, 3.0,
                         block_names=None, priorities=30,
                         check_textkeys=True)
    if seq is not None and os.path.isfile(orig):
        animated = set(seq_blocks(read(orig).roots[0]))
        blocks = seq_blocks(seq)
        extra = set(blocks) - animated
        expect(errs, len(animated) >= 117, "creature roundtrip: original has %d blocks" % len(animated))
        expect(errs, extra <= {"Camera01", "Quiver", "Weapon", "magicNode"},
               "creature roundtrip unexpected extra blocks: %r" % sorted(extra))
        for name, (cb, ip, data) in blocks.items():
            if data is None:
                errs.append("creature roundtrip/%s no data" % name)
                continue
            nq, nt, ns = data_key_counts(data)
            exp = 91 if name in animated else 2
            if nq != nt or nq != ns or nq != exp:
                errs.append("creature roundtrip/%s key counts q/t/s %d/%d/%d != %d" % (name, nq, nt, ns, exp))
                break
            check_quats(errs, "creature roundtrip/%s" % name, data.quaternion_keys)
        errs.extend(compare_reexport(orig, outkf, label="creature roundtrip", min_blocks=115))
    else:
        if not os.path.isfile(orig):
            errs.append("missing asset %s" % orig)
    return errs


def v_creature_manager(out, repo, assets):
    errs = []
    orig = os.path.join(assets, "idle.kf")
    animated = set()
    if os.path.isfile(orig):
        animated = set(seq_blocks(read(orig).roots[0]))
    else:
        errs.append("missing asset %s" % orig)
    def expected_keys(sn, bname):
        if sn == "Idle":
            return 91 if bname in animated else 2
        return 15 if bname == "Bip01" else 2
    _verify_manager(errs, os.path.join(out, "managertest.nif"),
                    ["Idle", "Open"], [3.0, 14.0 / 30.0], [0, 2],
                    121, 122, 122, expected_keys,
                    exp_priority=lambda sn, bname: 30 if bname in animated else 0)
    return errs


VERIFIERS = {
    "synthetic_basic": v_synthetic_basic,
    "synthetic_offset": v_synthetic_offset,
    "synthetic_clip": v_synthetic_clip,
    "synthetic_names": v_synthetic_names,
    "synthetic_signscale": v_synthetic_signscale,
    "synthetic_oldheader": v_synthetic_oldheader,
    "synthetic_batch": v_synthetic_batch,
    "synthetic_manager": v_synthetic_manager,
    "synthetic_geometry_gate": v_synthetic_geometry_gate,
    "prepare_fixture": v_prepare_fixture,
    "import_merged": v_import_merged,
    "import_direct": v_import_direct,
    "creature_roundtrip": v_creature_roundtrip,
    "creature_manager": v_creature_manager,
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--case", action="append", required=True)
    ap.add_argument("--pyffi", default=os.environ.get("PYFFI_VENDOR"))
    ap.add_argument("--assets", default="",
                    help="creature folder with skeleton.nif + idle.kf (for --case creature_*)")
    args = ap.parse_args()
    setup_pyffi(args.pyffi)
    failed = 0
    for case in args.case:
        errs = VERIFIERS[case](args.out, "", args.assets)
        if errs:
            failed += 1
            print("FAIL %s" % case)
            for e in errs[:20]:
                print("   " + e)
        else:
            print("PASS %s" % case)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
