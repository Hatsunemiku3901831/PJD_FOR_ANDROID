"""用离线 NativeAOT 包和运行层 NDK 编译安卓着色器程序。"""

import os
import shutil

from pjd import config, shaders
from pjd.elf import check_elf
from pjd.toolchain import LLVM, TOOLS


def build(cfg):
    feed = cfg.main / "private/build/shader-feed"
    if not feed.is_dir():
        raise ValueError(f"缺少 {feed}，请按 docs/SETUP.md 准备 NativeAOT 包")
    dotnet = cfg.executable("dotnet")
    work = cfg.build / "shaders"
    work.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PATH=os.pathsep.join([str(cfg.tools["ndkRuntime"] / LLVM),
                                                 str(dotnet.parent), os.environ["PATH"]]),
               DOTNET_ROOT=str(dotnet.parent), DOTNET_CLI_TELEMETRY_OPTOUT="1",
               DOTNET_GENERATE_ASPNET_CERTIFICATE="false",
               DOTNET_CLI_HOME=str(work / "home"), NUGET_PACKAGES=str(cfg.build / "aot"))
    shaders.run_tool([dotnet, "publish", cfg.root / "native/shaders", "-r", "linux-bionic-arm64", "-m:1",
                  "--source", feed, *shaders.build_options(work)], env, work / "publish.log")
    program = work / "translator/Shaders"
    check_elf(program, TOOLS["ndkRuntime"].version)
    target = work / "libpjdf_shaders.so"
    shutil.copyfile(program, target)
    return target


if __name__ == "__main__":
    print(build(config.load(require_inputs=False)))
