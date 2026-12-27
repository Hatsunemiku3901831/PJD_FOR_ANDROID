"""在已授权测试机运行自制输入和 Swift 用例。手机总入口为 python -B -m pjd.device。"""

import json
import re
import shlex
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from multiprocessing import Process
from pathlib import Path, PurePosixPath

from pjd import config, ctest

REMOTE = "/data/local/tmp/pjdfa-s2"
VARIANTS = ("debug", "release")


def main():
    from pjd import device_cases, device_tests

    cfg = config.load()
    app = local_app(cfg)
    requests = device_cases.prepare(cfg)
    # Linux、Android 产品、Android Swift Testing 各用自己的构建目录。
    with ThreadPoolExecutor(2) as pool:
        hosts = pool.submit(prepare_hosts, cfg, requests)
        tests = pool.submit(device_tests.prepare, cfg)
        package_probes(cfg, app)
        hosts.result()
        tests.result()
    timed_phone(cfg, app, requests)
    device_cases.verify(cfg, requests)
    print("ALL PASS")


def prepare_hosts(cfg, requests):
    from pjd import device_cases, modkit

    modkit.test(cfg)
    for variant in VARIANTS:
        modkit.build(cfg, False, variant == "release")
        device_cases.host(cfg, requests, variant)
    device_cases.verify(cfg, requests, device_cases.PLATFORMS[:2])


def local_app(cfg):
    app_dir = cfg.root / "private/lab/S2/app"
    if not (app_dir / "s2app.py").is_file():
        raise SystemExit(f"缺少仅本机使用的 S2 试验应用 {app_dir}")
    sys.path.insert(0, str(app_dir))
    import s2app

    return s2app


def package_probes(cfg, app):
    from pjd import modkit

    for variant in VARIANTS:
        release = variant == "release"
        modkit.build(cfg, True, release)
        modkit.build(cfg, True, release, "PJDFProbe")
        print(variant, app.package(cfg, variant), flush=True)


def timed_phone(cfg, app, requests):
    start = time.monotonic()
    adb = test_phone(cfg)
    if app.package_present(adb):
        raise RuntimeError(f"已有 {app.PKG}，保留现场")
    # 只有手机步骤计入总时限。父进程持有目录，子进程超时也会清理。
    with device_files(adb, REMOTE, []):
        worker = Process(target=phone_steps, args=(cfg, adb, requests))
        worker.start()
        worker.join(max(0, 900 - (time.monotonic() - start)))
        if worker.is_alive():
            worker.terminate()
            worker.join(3)
            if app.package_present(adb):
                subprocess.run([*adb, "uninstall", app.PKG], check=True, timeout=30)
            raise TimeoutError("手机测试超过 900 秒")
    check_cleanup(adb, app)
    if worker.exitcode:
        raise SystemExit(f"手机测试失败，退出码 {worker.exitcode}")
    print(f"手机步骤通过，共 {time.monotonic() - start:.1f} 秒")


def phone_steps(cfg, adb, requests):
    from pjd import device_tests

    sys.stdout.reconfigure(encoding="utf-8")
    run_cases(cfg, adb, local_app(cfg), requests)
    await_cool(adb)
    device_tests.run(cfg, adb)


def test_phone(cfg):
    adb = cfg.executable("adb")
    serial = ctest.test_device(subprocess.check_output([adb, "devices", "-l"], text=True, timeout=10))
    if not serial:
        raise SystemExit("没有跑，未连接已授权的 Mate X3（ALT-AL00）")
    return [adb, "-s", serial]


@contextmanager
def device_files(adb, folder, local_files):
    path = PurePosixPath(folder)
    if path.parts[:4] != ("/", "data", "local", "tmp") or len(path.parts) < 5 or \
            not path.parts[4].startswith("pjdfa-") or ".." in path.parts:
        raise ValueError(f"测试目录不在项目范围内 {folder}")
    remote = path.as_posix()
    quoted = shlex.quote(remote)
    # 用 mkdir 的结果确认这是本次新建的目录。已有的目录和文件一律保留。
    subprocess.run([*adb, "shell", f"mkdir {quoted}"], check=True, timeout=10)
    try:
        if local_files:
            subprocess.run([*adb, "push", *local_files, remote], check=True, timeout=150)
        yield remote
    finally:
        subprocess.run([*adb, "shell", f"rm -r {quoted}"], check=True, timeout=15)


def run_cli(adb, remote, argv, stdin=b"", timeout=175):
    # Windows 的 adb shell 即使带 -T 也会把 LF 转成 CRLF，还把 0x1a 当成输入末尾。
    # 用 push 传输入，exec-out 按原字节取回退出码、stdout 长度和两个输出流。
    source = "/dev/null"
    if stdin:
        with tempfile.TemporaryDirectory(dir=config.load().build) as tmp:
            path = Path(tmp, ".request")
            path.write_bytes(stdin)
            subprocess.run([*adb, "push", str(path), remote + "/.request"], check=True, capture_output=True, timeout=10)
            source = ".request"
    command = (f"cd {shlex.quote(remote)} && {{ {shlex.join(argv)} < {source} > .stdout 2> .stderr; "
               "echo $?; wc -c < .stdout; cat .stdout .stderr; }")
    data = subprocess.check_output([*adb, "exec-out", command], timeout=timeout)
    code, size, payload = data.split(b"\n", 2)
    return subprocess.CompletedProcess(argv, int(code), payload[:int(size)], payload[int(size):])


def await_cool(adb):
    until = time.monotonic() + 155
    command = "dumpsys battery | grep temperature; dumpsys thermalservice | grep 'Thermal Status:'"
    while True:
        text = subprocess.check_output([*adb, "shell", command], timeout=10, text=True)
        status = int(re.search(r"Thermal Status:\s*(\d+)", text)[1])
        battery = int(re.search(r"temperature:\s*(\d+)", text)[1]) / 10
        print(f"热状态 {status}，电池 {battery:.1f} °C", flush=True)
        if status < 3 and battery < 42:
            return
        if time.monotonic() >= until:
            raise TimeoutError("手机仍需降温，停止本次测量")
        time.sleep(5)


def run_cases(cfg, adb, app, requests):
    results = cfg.logs / "S2"
    failures = []
    await_cool(adb)
    inputs = [path for path in (cfg.build / "S2/input").iterdir() if path.is_file()]
    with device_files(adb, REMOTE + "/cli", inputs) as remote:
        subprocess.run([*adb, "shell", f"mkdir {remote}/out"], timeout=10, check=True)
        for variant in VARIANTS:
            target = results / f"cli-{variant}"
            binary = cfg.build / "modkit/android" / variant / "pjdmod"
            with device_files(adb, remote + "/" + variant, [binary]) as work:
                subprocess.run([*adb, "shell", f"chmod 700 {work}/pjdmod"], check=True, timeout=10)
                failures += run_requests(adb, remote, f"{work}/pjdmod", requests, target)
    for variant in VARIANTS:
        await_cool(adb)
        target = results / f"app-{variant}"
        try:
            metrics = app.run(cfg, adb, variant, requests, target,
                              rounds=20 if variant == "release" else 1, crash=variant == "debug")
            print(target.name, metrics, flush=True)
        except (RuntimeError, ValueError, AssertionError, subprocess.SubprocessError, TimeoutError) as error:
            failures.append(f"{target.name} 试验应用失败 {error}")
    if failures:
        raise ValueError("\n".join(failures))


def run_requests(adb, remote, binary, requests, target):
    folder = target / "responses"
    folder.mkdir(parents=True, exist_ok=True)
    failures, timings = [], {}
    for name, request in requests:
        operation, data = request.split(b"\n", 1)
        start = time.monotonic()
        try:
            result = run_cli(adb, remote, [binary, operation.decode()], data)
        except subprocess.TimeoutExpired:
            failures.append(f"{target.name}/{name} 超时")
            continue
        timespan = time.monotonic() - start
        timings[name] = round(timespan * 1000, 2)
        print(f"{target.name} {name} 退出 {result.returncode}，{timespan:.3f} 秒", flush=True)
        if result.returncode not in (0, 1) or (result.returncode == 0 and result.stderr):
            (target / f"{name}.stderr").write_bytes(result.stderr)
            failures.append(f"{target.name}/{name} 异常退出或有额外输出，见 {target}")
            continue
        response = result.stderr if result.returncode else result.stdout
        (folder / name).write_bytes(bytes([result.returncode]) + response)
    (target / "elapsed-ms.json").write_text(json.dumps(timings, indent=2), "utf-8")
    return failures


def check_cleanup(adb, app):
    if app.package_present(adb):
        raise RuntimeError(f"残留试验应用 {app.PKG}")
    subprocess.run([*adb, "shell", f"test ! -e {REMOTE}"], timeout=10, check=True)
    print("已确认试验应用卸载，设备测试目录已清理")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
