"""从散文件编制配方、套用到五个模块，翻译着色器，最后整体发布生成目录。"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pjd import config, features, manifest, recipe, recipe_build, recipe_check, shaders


def input_headers(profile, out):
    """宿主构建使用输入表和演奏布局，模块和着色器的发布目录不含宿主头文件。"""
    from pjd import glyphs
    tables = {"font_glyphs.h": glyphs.header(),
              "ext_overlay_table.h": _overlay(profile / "overlay.tsv"),
              "play_layout.h": (profile / "play_layout.h").read_text("utf-8"),
              "PJDKeyMap.h": _keyboard(profile.parents[1] / profile.name / "keyboard.tsv")}
    out.mkdir(parents=True, exist_ok=True)
    for name, data in tables.items():
        path = out / name
        if not path.is_file() or path.read_text("utf-8") != data:
            path.write_text(data, "utf-8", newline="\n")


def _keyboard(path):
    # 前 16 位按 dm_input.h 的 NpadButton 顺序，后 8 位按 PJDKeyboard.h 的轴方向顺序。
    functions = "Circle Cross Triangle Square L3 R3 L1 R1 L2 R2 Plus Minus Left Up Right Down".split()
    functions += [side + "Stick" + direction for side in "LR" for direction in ("Up", "Down", "Left", "Right")]
    names = {"Semicolon": "SEMICOLON", "LeftShift": "SHIFT_LEFT", "Spacebar": "SPACE",
             "ReturnOrEnter": "ENTER", "Escape": "ESCAPE", "Tab": "TAB"}
    names.update({d + "Arrow": "DPAD_" + d.upper() for d in ("Up", "Down", "Left", "Right")})
    rows = path.read_text("utf-8").splitlines()
    if not rows or rows[0] != "key\tfunction\tnote":
        raise ValueError(f"{path}:1 键位表头不符")
    keys = {}
    for number, line in enumerate(rows[1:], 2):
        fields = line.split("\t")
        if len(fields) != 3:
            raise ValueError(f"{path}:{number} 键位表应为三列")
        key, name, _ = fields
        code = key[-1] if re.fullmatch("Key[A-Z]", key) else names.get(key)
        if not code or code in keys or name not in functions:
            raise ValueError(f"{path}:{number} 键名重复或未知键位 {key} {name}")
        keys[code] = functions.index(name)
    if len(keys) != 25:
        raise ValueError(f"{path} 应有 25 个键位")
    body = "".join(f"    {{&(const GCKeyCode){{AKEYCODE_{code}}}, {fn}}},\n" for code, fn in keys.items())
    return ("#pragma once\nstatic const struct { const GCKeyCode *code; int fn; } pjd_keys[] = {\n" +
            body + "};\n")


def _overlay(path):
    layouts = {"phone": {}, "tablet": {}}
    for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
        if line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 10:
            raise ValueError(f"{path}:{number} 布局应为十列")
        layout, name, kind, anchor, x, y, w, h, button, label = fields
        frame = (anchor, x, y, w, h)
        if (layout not in layouts or name in layouts[layout] or
                not all(re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", v) for v in frame) or
                float(anchor) not in (0, 0.5, 1) or abs(float(x)) > 1 or
                not all(0 < float(v) <= 1 for v in (y, w, h))):
            raise ValueError(f"{path}:{number} 重复、未知布局或坐标尺寸错误 {layout} {name}")
        if kind == "button":
            if name not in "a b x y ls rs l r zl zr plus minus left up right down".split() or button != "DM_BTN_" + name.upper():
                raise ValueError(f"{path}:{number} 未知按键 {name} {button}")
        elif kind not in ("menu", "stick_l", "stick_r") or name != kind or button != "-":
            raise ValueError(f"{path}:{number} 未知控件 {name} {kind}")
        coords = ", ".join(v + ("f" if "." in v else ".0f") for v in frame)
        text = json.dumps("" if label == "~" else label, ensure_ascii=False)
        layouts[layout][name] = f'{{OV_{kind.upper()}, {coords}, {button if button != "-" else "0"}, {text}, "{name}"}}'
    if len(layouts["phone"]) != 19 or list(layouts["tablet"]) != list(layouts["phone"]):
        raise ValueError(f"{path} 手机和平板应各有 19 个控件，次序相同")
    result = "#pragma once\n#undef DM_AOV_N\n#undef DM_AOV_PHONE\n#undef DM_AOV_TABLET\n#define DM_AOV_N 19\n"
    for layout, controls in layouts.items():
        result += f"#define DM_AOV_{layout.upper()} \\\n    " + ", \\\n    ".join(controls.values()) + "\n"
    return result


def run(args):
    cfg = config.load()
    if args.check:
        manifest.check(cfg, cfg.build / "generated")
        print("生成清单、输入和产物一致")
    else:
        generate(cfg, args.display, args.framerate)


def generate(cfg, display="720p", framerate=60, *, verify=False):
    output = cfg.build / "generated"
    preset = manifest.display_preset(cfg.profile, display)
    if framerate != 60:
        raise ValueError(f"当前版本尚未支持 {framerate} 帧")
    sources = manifest.sources(cfg)
    plan = dict(format=manifest.FORMAT, generator=manifest.generator(cfg), display=display, framerate=framerate,
                features=features.enabled(cfg.profile), inputs={key: manifest.digest(path) for key, path in sources.items()})
    if not verify and (output / "manifest.json").is_file():
        old = manifest.read(output)
        if all(old.get(key) == value for key, value in plan.items()):
            manifest.compare(old["files"], manifest.files(output, cfg.profile))
            print("输入与生成器未变，已核对并复用现有产物")
            return output

    cfg.build.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cfg.build) as tmp:
        stage = _stage(cfg, Path(tmp) / "first", sources, preset, plan)
        if verify:
            again = _stage(cfg, Path(tmp) / "repeat", sources, preset, plan)
            if (stage / "manifest.json").read_bytes() != (again / "manifest.json").read_bytes():
                raise ValueError("两次独立生成的清单或产物摘要不一致，保留原产物")
            print("两次独立生成的清单和全部产物摘要一致")
        publish(stage, output)
    return output


def _stage(cfg, work, sources, preset, plan):
    start = time.monotonic()
    stage = work / "generated"
    stage.mkdir(parents=True)
    _build(cfg, stage, sources, preset)
    data = dict(plan, files=manifest.files(stage, cfg.profile))
    (stage / "manifest.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", "utf-8", newline="\n")
    print(f"生成 {len(data['files']) + 1} 个文件，耗时 {time.monotonic() - start:.2f} 秒，"
          f"着色器包 {data['files']['shaders.dmsv']}")
    return stage


def _build(cfg, stage, sources, preset):
    work = stage.parent
    extra = [_display_patch(cfg, work, preset)] if preset else []
    with ThreadPoolExecutor(max_workers=1) as pool:
        shader = pool.submit(shaders.build, cfg, sources, work / "shader", stage / "shaders.dmsv")
        modules = recipe_build.generate(cfg, work / "direct", extra_patches=extra)
        for name, pos, other, addr in recipe_check.audit(modules):
            print(f"两字巧合 {name}+{pos:#x} 和 {other}+{addr:#x}")
        (stage / "mods").mkdir()
        for module, (raw, data) in modules.items():
            for suffix, content in zip(recipe.FILES, recipe.apply(raw, data), strict=True):
                (stage / "mods" / f"{module}.{suffix}").write_bytes(content)
        shader.result()


def _display_patch(cfg, work, preset):
    # 显示档的字面替换值来自配置，改写器仍按地址逐字核对旧值。
    build = (cfg.exefs / "main").read_bytes()[64:80].hex()
    offset, original, replacement, label = preset
    size = len(bytes.fromhex(replacement))
    if not size or size % 4 or offset % 4 or size != len(bytes.fromhex(original)):
        raise ValueError(f"显示档 {label} 的改写值长度或地址无效")
    path = work / "display.py"
    cuts = {build: [preset]}
    sources = {build: {offset: [(size, None)]}}
    path.write_text(f"CUTS = {cuts!r}\nRECIPE_SOURCES = {sources!r}\n", encoding="utf-8")
    return path


def publish(stage, output):
    if not output.exists():
        stage.rename(output)
        return
    # Windows 上打开的句柄可能令第二步改名失败。旧版一直留在临时目录之外，成功后才收走。
    previous = output.with_name(output.name + ".previous")
    output.rename(previous)
    try:
        stage.rename(output)
    except OSError:
        previous.rename(output)
        raise
    previous.rename(stage.parent / "previous")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="重做两次并比较清单和全部摘要")
    args = parser.parse_args()
    cfg = config.load()
    if args.verify:
        subprocess.run([sys.executable, "-B", "-m", "unittest", "tests.test_manifest"], cwd=cfg.root, check=True)
    generate(cfg, verify=args.verify)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
