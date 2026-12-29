"""用内核的 r30 工具链编译 JNI，并保留与装包版本对应的调试符号。"""

import subprocess

from pjd import modkit
from pjd.elf import check_elf
from pjd.toolchain import TOOLS, wsl_command


def prepare(cfg, jni_folder, *, release):
    kit = modkit.build(cfg, android=True, release=release, product="PJDKit")
    bridge = kit.with_name("libpjdfjni.so")
    tools = cfg.tools["ndkSwift"] / "toolchains/llvm/prebuilt/linux-x86_64/bin"
    ndk = TOOLS["ndkSwift"].version
    folder = kit.parent.relative_to(cfg.root).as_posix()
    command = [
        tools / "clang", "--target=aarch64-linux-android31", "-std=c17", "-O2", "-g", "-fPIC",
        "-shared", "-fvisibility=hidden", "-Wall", "-Wextra", "-Werror", "-Wl,--no-undefined",
        "-Wl,-z,max-page-size=16384", "-Wl,-z,common-page-size=16384", "-Wl,--build-id=sha1",
        f"-Wl,-soname,{bridge.name}", "-I", "modkit/include", "android/app/src/main/cpp/kit_jni.c",
        f"-L{folder}", "-lPJDKit", "-o", f"{folder}/{bridge.name}",
    ]
    subprocess.run(wsl_command(cfg.tools, *command), cwd=cfg.root, check=True, timeout=30)
    check_elf(bridge, ndk)

    # 两份原件留在 modkit/android 下对应的变体目录，崩溃回溯按 Build ID 使用同次链接的原件。
    jni_folder.mkdir(parents=True, exist_ok=True)
    for source in (kit, bridge):
        target = jni_folder / source.name
        strip = [tools / "llvm-strip", "--strip-unneeded", "-o", target.relative_to(cfg.root).as_posix(),
                 source.relative_to(cfg.root).as_posix()]
        subprocess.run(wsl_command(cfg.tools, *strip), cwd=cfg.root, check=True, timeout=20)
        check_elf(target, ndk)
