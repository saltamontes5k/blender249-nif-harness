# blender249-nif-harness

Headless regression harness for the **Blender 2.49b NIF Scripts fix** repository
(`blender-2.49b-oblivion-creature-nif-export-fix`, Oblivion / Fallout 3 animation,
skinning and import patches).

It drives Blender 2.49b (`blender.exe -b <default.blend> -P blender/run_case.py`) through a
set of synthetic and real-asset cases, then validates the produced `.kf` / `.nif` files
byte-structurally and numerically with PyFFI 2.2.3.

## Requirements

- Blender 2.49b (`D:\Blender\Bin\Blender\blender.exe` by default; override with
  `--blender` or `$env:BLENDER249`). The deployed NIF scripts in the Blender install can
  be used with `--no-repo-override`.
- A loadable default `.blend` for background mode. `--base-blend` (auto-detected:
  `<blender dir>/../../../User/Blender/en/.B.blend`, the file shipped with Blender 2.49).
  A bare `blender.exe -b -P script.py` has no screen and crashes when the NIF exporter
  touches object selection, so one must be loaded.
- Python 3.13 with PyFFI 2.2.3 importable (`--pyffi <dir>` or `$env:PYFFI_VENDOR`;
  default auto-detect: `./vendor/pyffi`, `../pyffi`, or plain `import pyffi` if installed).
  PyFFI 2.2.3 is BSD-3-Clause.
- The NIF scripts fix repo next to this one (`--repo ../blender-2.49b-oblivion-creature-nif-export-fix`,
  the default). Its `scripts/bpymodules`, `scripts/export`, `scripts/import` are put on
  `sys.path` inside Blender; `pyffi` still comes from the Blender install.
- For `--full`: `--assets` pointing at a creature folder that contains `skeleton.nif` and
  `idle.kf` (e.g. `<Oblivion>/Data/Meshes/Creatures/<creature>`). Without `--assets` the
  two full cases are skipped.

## Usage

```powershell
C:\Python313\python.exe run_harness.py              # fast synthetic cases (~10 s)
C:\Python313\python.exe run_harness.py --full       # + real creature round trip & NiControllerManager
C:\Python313\python.exe run_harness.py --only synthetic_manager import_cases
C:\Python313\python.exe run_harness.py --full --assets "C:\Games\Oblivion\Data\Meshes\Creatures\<creature>"
C:\Python313\python.exe run_harness.py --only creature_roundtrip --assets "C:\Games\Oblivion\Data\Meshes\Creatures\<creature>"
```

Outputs and per-case `blender.log` files go to `out/<case>/` (override with `--out`).
Exit code is 0 only when every case passes. Each case prints `PASS`/`FAIL` with the first
verification errors.

## Cases

| Case | What it checks |
|---|---|
| `synthetic_basic` | 3-bone armature, action `Idle`, KF export as `handtohandattackleft.nif`: sequence `AttackLeft_HandToHand`, CYCLE_CLAMP, action-relative time base (keys at 1/30 s), start/end text keys, all 3 bones keyed (animated 5 keys, static 2 constant rest keys), priority 30, unit + hemisphere-aligned quaternions, 90° rotation preserved |
| `synthetic_offset` | scene frames 10..14 with keys at 10/12/14 → sequence start 0, stop 4/30 s (was stop &lt; start before the fix) |
| `synthetic_clip` | keys 1..5 with scene 1..3 → sequence clipped to 2/30 s, 3 keys, warning logged |
| `synthetic_names` | filename → AnimGroup mapping: `idle`→`Idle`, `handtohandidle`→`Idle_HandToHand`, `runforward`→`FastForward`, all loop |
| `synthetic_signscale` | input quats with q/−q sign flips → output adjacent dots ≥ 0; single constant scale key 2.0 preserved; scale animation 1→2 preserved |
| `synthetic_oldheader` | `EXPORT_KF_OLD_HEADER` writes 20.0.0.4 / user_version 10 KFs (default is 20.0.0.5 / 11) |
| `synthetic_batch` | `EXPORT_ANIM_ALL_ACTIONS` KF-only: 3 actions (`Idle`, `AttackLeft_HandToHand`, `Forward`) → `idle.kf`, `handtohandattackleft.kf`, `forward.kf` with canonical names, cycles and durations |
| `synthetic_manager` | `EXPORT_ANIMATION=0` + all actions → `NiControllerManager` graph on root: flags 12, MTTC flags 44 with extra targets, 2 sequences `Idle`/`Open`, shared string palette, `NiDefaultAVObjectPalette` (root + bones), BSXFlags animated bit, all controlled blocks have real `NiTransformData`, priorities 0 |
| `synthetic_geometry_gate` | geometry-only export: `skeleton.nif` gets rest default `NiTransformController`/interpolator (flags 12, FLT_MAX/FLT_MIN, no data) per bone; `body.nif` gets zero controllers/interpolators |
| `prepare_fixture` | writes `skeleton.nif` + `idle.kf` for import cases |
| `import_merged` | imports fixture `skeleton.nif` + `idle.kf` (normal KF merge): armature, 3 action channels, 30 fps, scene 1..31, Anim buffer |
| `import_direct` | imports `skeleton.nif` only, then imports `idle.kf` directly onto the selected armature: identical channels/curve points (≤5e-4) to merged import, HSV/const extended curves, re-export round trip reproduces fixture KF |
| `creature_roundtrip` (`--full`) | real creature `skeleton.nif` + `idle.kf` import → KF export: 121 blocks (117 original + 4 helper bones), every block has data, 91 per-frame keys, quats continuous, all 115 per-frame blocks match original numerically (≤1e-3), constant 2-key blocks resampled constant |
| `creature_manager` (`--full`) | real creature import + second action `Open` → embedded manager NIF: sequences `Idle` (3.0 s, 91 keys) and `Open` (0.467 s, 15 keys on Bip01), 121 blocks each, 122 MTTC extra targets, 122 palette objects; priorities 30 from imported constraints, 0 for the 4 helper bones |

The two `--full` cases expect a creature folder with the same layout as the reference actor:
`idle.kf` with 117 controlled blocks (115 per-frame bones + `Bip01`/`Bip01 NonAccum` with 2
keys) and a 121-bone `skeleton.nif` (`Camera01`, `Quiver`, `Weapon`, `magicNode` helpers).

## Layout

```
run_harness.py            Python 3 driver: runs Blender cases + verifies
blender/run_case.py       Python 2.6 script executed inside Blender 2.49
verify/verify_cases.py    PyFFI 2.2.3 checks (also standalone: verify_cases.py --out out --case ...)
out/                      generated outputs (gitignored)
```

## Blender 2.49 notes baked into the harness

- `msg_progress` is patched to a no-op: `DrawProgressBar` raises in background mode.
- `Blender.Draw.PupMenu` is patched to log `PUPMENU ...` instead of raising.
- `Mathutils.Quaternion(axis, angle)` takes the angle in **degrees** in Blender 2.49
  (verified: 90 → w=z=0.7071), even though pose `ipo` values use radians elsewhere.
- `Armature.NLA.NewAction()` creates `DefaultAction`; rename with `act.name = ...`.
- A loaded `.blend` is required for `Object.sel`/selection APIs in background mode.
- An action's inactive channels can still be evaluated by frame (`ipo[const][frame]`).
