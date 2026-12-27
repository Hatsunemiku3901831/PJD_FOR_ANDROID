"""电脑端工具位置、版本和检查。工具目录都可由 local.properties 覆盖。"""

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

LOCAL = Path(os.environ.get("LOCALAPPDATA", Path.home()))
NX = Path(os.environ.get("APPDATA", Path.home())) / "nx2android/toolchains"
SDK = LOCAL / "Android/Sdk"
LLVM = "toolchains/llvm/prebuilt/windows-x86_64/bin"
SHADERS = "shader-tools/windows-x86_64"
GRADLE_SHA = "f397b287023acdba1e9f6fc5ea72d22dd63669d59ed4a289a29b1a76eee151c6"


@dataclass(frozen=True)
class Tool:
    group: str
    version: str
    home: Path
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


def checks(root, tools):
    for name, home in tools.items():
        passed, message = check(name, home)
        yield passed, f"[{TOOLS[name].group}] {message}"
    yield True, "[swift] S1 以后才有"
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
