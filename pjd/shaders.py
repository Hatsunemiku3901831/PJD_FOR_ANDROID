"""按日版的 BNSH 清单拆分，用当前源码构建的翻译器生成 Android 着色器包。"""

import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
from xml.sax.saxutils import escape

from pjd.runtime import DM, shader_inventory

TABLES = ("shader_map.tsv", "shader_facts.tsv", "shader_pairs.tsv")
REFS = ("Microsoft.IO.RecyclableMemoryStream", "MsgPack", "Humanizer", "Gommon", "System.CodeDom")


def build(cfg, sources, work, output):
    work.mkdir()
    logs = cfg.logs / "B2"
    logs.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, DM_GAME=cfg.profile.name, DM_GAMES_DIR=str(cfg.profile.parent),
               DM_SPLIT_AOC=str(work / "aoc"), DOTNET_CLI_TELEMETRY_OPTOUT="1",
               DOTNET_GENERATE_ASPNET_CERTIFICATE="false", DM_SHADER_CBUF_BOUNDS="0",
               PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", WORK=str(work))
    with ThreadPoolExecutor(max_workers=2) as pool:
        command = [cfg.executable("dotnet"), "build", cfg.root / "native/shaders",
                   *build_options(work), f"-p:RestoreSources={work}"]
        translator = pool.submit(run_tool, command, env, logs / "shader_dotnet.log")
        _split(cfg, sources, work, env, logs)
    translator.result()
    run_tool([cfg.executable("dotnet"), work / "translator/Shaders.dll", cfg.images / "romfs.img",
          cfg.profile / "shader_tasks.tsv", output], env, logs / "shader_vk.log")
    expected = []
    for line in (work / TABLES[0]).read_text("utf-8").splitlines():
        if ".bin\t" in line:
            _, _, stage, key, _ = line.split("\t")
            expected.append([key, {"vertex": 0, "pixel": 1}[stage]])
    count, total, complete = shader_inventory(output, {"schema": 1, "expected": expected})
    if not complete or not count:
        raise ValueError(f"翻译清单与拆分结果不符，译出 {count}/{total}，见 {logs / 'shader_vk.log'}")
    print(f"着色器已核对 {count}/{total} 段，失败 0 段")


def run_tool(command, env, log):
    with log.open("wb") as out:
        result = subprocess.run(command, env=env, stdout=out, stderr=subprocess.STDOUT, timeout=90)
    if result.returncode:
        raise ValueError(f"{log.stem} 失败，退出码 {result.returncode}，见 {log}")


def build_options(work):
    # 离线使用上游随附的五份依赖。翻译器、Ryujinx 和 SPIR-V 生成器都从源码编译。
    tools = DM / "gfx/tools"
    refs = ";".join(str(tools / "dmsh_xlate_bin" / f"{name}.dll") for name in REFS)
    targets = work / "offline.targets"
    targets.write_text(f"""<Project>
  <ItemGroup Condition="'$(MSBuildProjectName)' == 'Ryujinx.Common'">
    <PackageReference Remove="Microsoft.IO.RecyclableMemoryStream;MsgPack.Cli;Humanizer;Gommon" />
    <Reference Include="{escape(refs)}" />
  </ItemGroup>
</Project>
""", encoding="utf-8")
    return ["-c", "Release", "-o", work / "translator", "--artifacts-path", work / "obj",
            f"-p:DirectoryBuildTargetsPath={targets}", "-p:NuGetAudit=false", "-p:GeneratePackageOnBuild=false"]


def _split(cfg, sources, work, env, logs):
    # 拆分器会扫描整棵目录树。只提供输入清单上的着色器，保留相对路径。
    device = work.stat().st_dev
    count = 0
    for relative, path in sources.items():
        if path.suffix.lower() != ".bnsh":
            continue
        target = work / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if device == path.stat().st_dev:
            target.hardlink_to(path)
        else:
            shutil.copyfile(path, target)
        count += 1
    print(f"日版 BNSH 文件 {count} 个")
    run_tool([cfg.executable("python"), "-B", DM / "gfx/tools/shader_split.py", work / "romfs",
          sources["exefs/main"], work / "pkg", *(work / table for table in TABLES)], env, logs / "shader_split.log")
    check_tables(cfg.profile, work)


def check_tables(profile, work):
    for name in TABLES:
        path = profile / name
        baseline = path.read_bytes().splitlines()
        actual = (work / name).read_bytes().splitlines()
        for n, (left, right) in enumerate(zip_longest(baseline, actual), 1):
            if left != right:
                raise ValueError(f"{path}:{n} 与本次拆分结果不符，保留原表")
    # 下列三张属于输入。日版没有冲突裁定、管线预热种子或额外变体请求。
    header = "dm_ctl_sha16\tchosen_pc\tclass\tcandidates\trecords"
    for name in ("shader_map.tsv.conflicts.tsv", "pso_manifest.tsv", "bf_want.tsv"):
        path = profile / name
        entries = [(n, row) for n, row in enumerate(path.read_text("utf-8").splitlines(), 1)
                   if row and not row.startswith("#")]
        if name.endswith(".conflicts.tsv"):
            if not entries or entries[0][1] != header:
                raise ValueError(f"{path} 缺少冲突表头")
            entries.pop(0)
        if entries:
            raise ValueError(f"{path}:{entries[0][0]} 出现未核实的着色器配置")
    print("三张拆分表逐行一致，冲突、预热和变体请求三张输入表均为空")
