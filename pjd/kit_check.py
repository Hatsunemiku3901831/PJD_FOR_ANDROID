"""独立 C 调用方和命令行逐字节对照，使用自制的纹理表。"""

import json
import re
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pjd import config, modkit
from pjd.toolchain import wsl_command

EXPORTS = {"pjd_call", "pjd_free", "pjd_kit_version"}


def main():
    cfg = config.load(require_inputs=False)
    with ThreadPoolExecutor(3) as pool:
        linux, android = [pool.submit(build_library, cfg, mobile) for mobile in (False, True)]
        cli = modkit.build(cfg, False, True)
        check_calls(cfg, linux.result(), cli)
        android.result()
    print("两端内核库的导出、版本和电脑端操作应答通过核对")


def build_library(cfg, android):
    library = modkit.build(cfg, android, True, "PJDKit")
    relative = library.relative_to(cfg.root).as_posix()
    output = subprocess.check_output(wsl_command(cfg.tools, "readelf", "-W", "--dyn-syms", relative),
                                     cwd=cfg.root, timeout=10)
    names = set()
    for row in output.decode().splitlines():
        cols = row.split()
        if len(cols) >= 8 and cols[4] in ("GLOBAL", "WEAK") and cols[5] in ("DEFAULT", "PROTECTED") and cols[6] != "UND":
            names.add(cols[7])
    if names != EXPORTS:
        raise ValueError(f"{relative} 导出缺少 {sorted(EXPORTS-names)}，多出 {sorted(names-EXPORTS)}")
    data = library.read_bytes()
    if modkit.kernel_digest(cfg).encode() + b"\0" not in data:
        raise ValueError(f"{relative} 未嵌入内核源码摘要")
    for word in (b"debug-trap", b"debug-wait", b"device-check"):
        if word in data:
            raise ValueError(f"{relative} 带有测试操作 {word.decode()}")
    print(f"{relative} 只导出规定的三个符号，无调试操作", flush=True)
    return library


def check_calls(cfg, library, cli):
    folder = library.parent.relative_to(cfg.root).as_posix()
    program = f"{folder}/call"
    compile_args = ["gcc", "-std=c17", "-Wall", "-Wextra", "-Werror", "-I", "modkit/include",
                    "tests/kit/call.c", f"-L{folder}", "-Wl,--allow-shlib-undefined", "-lPJDKit", "-o", program]
    subprocess.run(wsl_command(cfg.tools, *compile_args), cwd=cfg.root, timeout=20, check=True)
    runtime = cfg.executable("swift").parent.parent / "lib/swift/linux"
    caller = ["env", f"LD_LIBRARY_PATH={folder}:{runtime}", program, modkit.kernel_digest(cfg)]
    command = [cli.relative_to(cfg.root).as_posix(), "call"]
    with tempfile.TemporaryDirectory(dir=cfg.build) as temp:
        file = Path(temp) / "自制 tex_db.bin"
        file.write_bytes(struct.pack("<6I", 1, 16, 0, 0, 17, 24) + "青\0".encode() + bytes(4))
        example = json.dumps({"files": [file.relative_to(cfg.root).as_posix()]}, ensure_ascii=False)
        cases = [
            ("device-inspect", example, "ok"),
            ("device-inspect", "{", "invalid"),
            ("device-inspect", '{"files":["missing/tex_db.bin"]}', "io"),
            ("device-check", "{}", "invalid"),
            ("debug-trap", "{}", "invalid"),
            ("debug-wait", "{}", "invalid"),
            ("device-inspect", example, "cancelled"),
        ]
        for op, source, code in cases:
            cancel = ["cancel"] if code == "cancelled" else []
            output = invoke(cfg, [*caller, op, source, *cancel])
            if not cancel and output != invoke(cfg, [*command, op], source.encode()):
                raise ValueError(f"{op} {code} 命令行应答与 C 接口不同")
            check_response(output, code)
            if op.startswith("debug-") and json.loads(output)["error"]["message"] != "不支持这项操作":
                raise ValueError(f"优化版仍保留 {op}")
            print(f"C 接口 {op} {code} 验证通过")


def invoke(cfg, command, data=b"", *, timeout=20):
    run = subprocess.run(wsl_command(cfg.tools, *command), cwd=cfg.root, input=data, capture_output=True, timeout=timeout)
    if run.returncode or run.stderr:
        raise ValueError(f"调用返回 {run.returncode}，标准错误 {run.stderr.decode('utf-8', 'replace')[:400]}")
    return run.stdout


def check_response(data, code):
    result = json.loads(data)
    if code == "ok":
        if set(result) != {"ok"} or result["ok"]["files"][0]["rows"] != [[17, "青"]]:
            raise ValueError("自制纹理表未能原样读回")
        return
    if set(result) != {"error"} or set(result["error"]) != {"code", "message"}:
        raise ValueError(f"错误应答格式不符 {result}")
    error = result["error"]
    if error["code"] != code or not re.search("[一-鿿]", error["message"]):
        raise ValueError(f"预期中文错误 {code}，收到 {error}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
