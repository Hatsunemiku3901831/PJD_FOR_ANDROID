"""从散文件编制配方、套用到五个模块，翻译着色器，最后整体发布生成目录。"""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pjd import config, manifest, recipe, recipe_build, recipe_check, shaders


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
                inputs={key: manifest.digest(path) for key, path in sources.items()})
    if not verify and (output / "manifest.json").is_file():
        old = manifest.read(output)
        if all(old[key] == value for key, value in plan.items()):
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
