"""电脑端工具位置、版本和检查。工具目录都可由 local.properties 覆盖。"""

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path, PurePosixPath

LOCAL = Path(os.environ.get("LOCALAPPDATA", Path.home()))
NX = Path(os.environ.get("APPDATA", Path.home())) / "nx2android/toolchains"
SDK = LOCAL / "Android/Sdk"
LLVM = "toolchains/llvm/prebuilt/windows-x86_64/bin"
SHADERS = "shader-tools/windows-x86_64"
WSL_DISTRO = "PJDF-24.04"
GRADLE_SHA = "f397b287023acdba1e9f6fc5ea72d22dd63669d59ed4a289a29b1a76eee151c6"


@dataclass(frozen=True)
class Tool:
    group: str
    version: str
    home: Path | PurePosixPath
    files: tuple[str, ...]


TOOLS = {
    "python": Tool("runtime", "3.12", Path(sys.executable).parent, (Path(sys.executable).name,)),
    "ndkRuntime": Tool("runtime", "27.2.12479018", NX / "android-ndk-r27c",
                       (f"{LLVM}/clang.exe", f"{LLVM}/llvm-readelf.exe", f"{SHADERS}/glslc.exe",
                        f"{SHADERS}/spirv-val.exe", "source.properties")),
    "dotnet": Tool("runtime", "10.0", NX / "dotnet", ("dotnet.exe",)),
    "adb": Tool("runtime", "", NX / "platform-tools", ("adb.exe",)),
    "jdk": Tool("app", "21", LOCAL / "PJDAndroid/jdk-21", ("bin/javac.exe", "bin/java.exe")),
    "platform": Tool("app", "36", SDK / "platforms/android-36", ("android.jar", "source.properties")),
    "buildTools": Tool("app", "36.0.0", SDK / "build-tools/36.0.0",
                       ("aapt2.exe", "d8.bat", "zipalign.exe", "source.properties")),
    "gradle": Tool("app", "8.11.1", Path("android"),
                   ("gradlew.bat", "gradlew", "gradle/wrapper/gradle-wrapper.jar",
                    "gradle/wrapper/gradle-wrapper.properties", "gradle/libs.versions.toml")),
    "wsl": Tool("swift", "2", Path(os.environ.get("SystemRoot", "")) / "System32", ("wsl.exe",)),
    "swift": Tool("swift", "6.4.4", PurePosixPath("/opt/swift"), ("usr/bin/swift",)),
    "ndkSwift": Tool("swift", "30.0.16248370", PurePosixPath("/opt/android-sdk/ndk/30.0.16248370"),
                     ("source.properties", "toolchains/llvm/prebuilt/linux-x86_64/bin/clang")),
}


def versions(name, home):
    if name in ("ndkRuntime", "platform", "buildTools", "gradle"):
        gradle = name == "gradle"
        path = home / ("gradle/wrapper/gradle-wrapper.properties" if gradle else "source.properties")
        values = {k.strip(): v.strip() for k, v in (line.split("=", 1) for line in path.read_text("utf-8").splitlines()
                                                   if "=" in line and not line.lstrip().startswith("#"))}
        if gradle:
            if values.get("distributionSha256Sum") != GRADLE_SHA:
                return ["分发包 SHA-256 不符"]
            return re.findall(r"/gradle-([\d.]+)-bin\.zip$", values.get("distributionUrl", ""))
        key = "AndroidVersion.ApiLevel" if name == "platform" else "Pkg.Revision"
        return [values.get(key, "")]
    flag, pattern = {
        "python": ("--version", rb"Python ([\d.]+)"),
        "dotnet": ("--list-sdks", rb"^([\d.]+) "),
        "jdk": ("-version", rb"javac ([\d.]+)"),
        "adb": ("version", rb"^Version ([\d.]+)"),
    }[name]
    result = subprocess.run([home / TOOLS[name].files[0], flag], capture_output=True, timeout=5)
    if result.returncode:
        return []
    return [v.decode() for v in re.findall(pattern, result.stdout + result.stderr, re.M)]


def check(name, home):
    spec = TOOLS[name]
    need = spec.version or "可运行版本"
    for file in spec.files:
        if not (home / file).is_file():
            return False, f"没有 {name}，需要 {need}，缺少 {home / file}"
    try:
        found = versions(name, home)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, f"无法检查 {name}，需要 {need}，{home}  {error}"
    for version in found:
        if version and (not spec.version or version == spec.version or
                        (name in ("python", "jdk", "dotnet") and version.startswith(spec.version + "."))):
            return True, f"有 {name} {version}  {home}"
    actual = ", ".join(found) or "未识别"
    return False, f"版本不对 {name}，需要 {need}，检测到 {actual}  {home}"


def wsl_command(tools, *args):
    return [tools["wsl"] / "wsl.exe", "-d", WSL_DISTRO, "--exec", *map(str, args)]


def swift_checks(tools):
    wsl = tools["wsl"] / "wsl.exe"
    if not wsl.is_file():
        yield False, f"没有 wsl，需要 WSL2 和 {WSL_DISTRO}，缺少 {wsl}"
        return
    swift = tools["swift"] / TOOLS["swift"].files[0]
    props, clang = (tools["ndkSwift"] / file for file in TOOLS["ndkSwift"].files)
    # 一次进入发行版。路径只作为位置参数传入，不拼进脚本。
    script = b'uname -r\n"$1" --version\n"$1" sdk list\ntest -x "$3" && cat "$2"\n'
    try:
        result = subprocess.run(wsl_command(tools, "sh", "-s", "--", swift, props, clang),
                                input=script, capture_output=True, timeout=8)
    except (OSError, subprocess.TimeoutExpired) as error:
        yield False, f"无法启动 WSL2 {WSL_DISTRO}，{error}"
        return
    output = result.stdout.decode("utf-8", "replace")
    for name, pattern in (("wsl", r"microsoft-standard-WSL(\d+)"), ("swift", r"Swift version ([\d.]+)"),
                          ("ndkSwift", r"Pkg.Revision\s*=\s*([\d.]+)")):
        found = re.search(pattern, output)
        expected = TOOLS[name].version
        place = f"{WSL_DISTRO} {tools[name]}"
        if not found or found[1] != expected:
            yield False, f"版本不对 {name}，需要 {expected}，检测到 {found[1] if found else '未识别'}  {place}"
        elif name == "swift" and f"swift-{expected}-RELEASE_android" not in output.splitlines():
            yield False, f"缺少 Swift Android SDK {expected}  {place}"
        else:
            yield True, f"有 {name} {expected}  {place}"


def checks(root, tools):
    for name, home in tools.items():
        if TOOLS[name].group == "swift":
            continue
        passed, message = check(name, home)
        yield passed, f"[{TOOLS[name].group}] {message}"
    for passed, message in swift_checks(tools):
        yield passed, f"[swift] {message}"
    for line in (root / "requirements.txt").read_text("utf-8").splitlines():
        package, required = line.split("==")
        try:
            actual = metadata.version(package)
        except metadata.PackageNotFoundError:
            actual = "未安装"
        if required == actual:
            yield True, f"有 {package} {actual}"
        else:
            yield False, f"{package} 需要 {required}，检测到 {actual}，运行 python -B -m pip install -r requirements.txt"
