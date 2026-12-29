"""在 WSL 的独立库逐步调用正式命令行。输入原件和输出都不进仓库。"""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def store(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), "utf-8")


class Run:
    def __init__(self, request):
        self.logs = Path(request["logs"])
        self.folder = Path(request["work"])
        self.folder.mkdir(parents=True)
        self.root = self.folder / "mods"
        self.exe = request["executable"]
        self.base = Path(request["base"])
        self.metrics = []
        self.started = time.monotonic()
        self.results = {}
        self.mounted = []

    def call(self, operation, **args):
        name = "device-" + operation
        request = dict(base=str(self.base), mods=str(self.root), **args)
        timing = self.folder / "time"
        result = subprocess.run(["/usr/bin/time", "-o", timing, "-f", "%e %M", self.exe, "call", name],
                                input=json.dumps(request).encode(), capture_output=True, timeout=600)
        if result.returncode:
            (self.logs / "error.log").write_bytes(result.stderr)
            raise ValueError(f"{name} 异常退出 {result.returncode}，见 {self.logs.name}/error.log")
        seconds, peak = timing.read_text().split()
        self.metrics.append(dict(operation=name, seconds=float(seconds), peak_kib=int(peak)))
        store(self.logs / "steps.json", self.metrics)
        if int(peak) > 512 * 1024:
            raise ValueError(f"{name} 峰值 {peak} KiB，超过 512 MiB")
        reply = json.loads(result.stdout)
        if "error" in reply:
            raise ValueError(name + "：" + reply["error"]["message"])
        return reply["ok"]

    def install(self, sources):
        packs = {}
        for i, (name, source) in enumerate(sources.items(), 1):
            outcome = self.call("import", source=source, media=str(self.folder / "media"),
                                available=shutil.disk_usage(self.folder).free, imported="2026-12-29T00:00:00Z")
            store(self.logs / f"import-{i:02}.json", outcome)
            if outcome["rejected"]:
                raise ValueError(f"{name} 未收下，{outcome['rejected']}")
            rows = outcome["packs"]
            if len(rows) != 1:
                raise ValueError(f"{name} 应有一个包，实际 {len(rows)}")
            row = rows[0]
            if row["result"] != "imported":
                raise ValueError(f"{name} 未收下，{row.get('reason', '身份重复')}")
            packs[name] = row["id"]
        return packs

    def apply(self, mode):
        applied = self.call("apply", mounted=self.mounted)
        folder = (self.root / applied["result"]).parent
        self.mounted.append(folder.name)
        listing = self.call("list")
        store(self.logs / f"{mode}.json", listing)
        roster = folder / "tables/roster.tsv"
        shutil.copyfile(roster, self.logs / f"{mode}.tsv")
        self.results[mode] = dict(folder=str(folder), seconds=round(time.monotonic() - self.started, 2),
                                  peak_kib=max(step["peak_kib"] for step in self.metrics))
        store(self.logs / "results.json", self.results)

    def scenario(self, sources):
        ids = self.install(sources)
        listing = self.call("list")
        for pack in listing["packs"]:
            if not pack["enabled"]:
                self.call("enable", id=pack["id"])
        if len(ids) == 1:
            self.apply("single")
            return
        order = list(ids.values())
        self.call("order", order=order)
        self.apply("all")
        self.call("disable", id=ids["EdenProject_Core"])
        self.apply("no-core")
        a, b = order.index(ids["EdenXPack"]), order.index(ids["X Song Pack"])
        order[a], order[b] = order[b], order[a]
        self.call("order", order=order)
        self.apply("swap")
        for key in order:
            if key != ids["EdenProject_Core"]:
                self.call("disable", id=key)
        self.apply("off")


def check_results(logs):
    from tools.pack_files import verify
    results = json.loads((logs / "results.json").read_bytes())
    task = json.loads((logs / "input.json").read_bytes())
    modes = {"single"} if len(task["sources"]) == 1 else {"all", "no-core", "swap", "off"}
    if results.keys() != modes:
        raise ValueError("本轮没有走完全部方案")
    for mode, row in results.items():
        listing = json.loads((logs / f"{mode}.json").read_bytes())
        ids = [p["id"] for p in listing["packs"] if p["enabled"]]
        folder = Path(row["folder"])
        if (folder / "tables/roster.tsv").read_bytes() != (logs / f"{mode}.tsv").read_bytes():
            raise ValueError("留样歌单与实际结果不同")
        row.update(verify(folder, Path(task["base"]), ids))
    print(json.dumps(results))


def main():
    if sys.argv[1:2] == ["check"]:
        return check_results(Path(sys.argv[2]))
    request = json.load(sys.stdin)
    run = Run(request)
    run.scenario(request["sources"])


if __name__ == "__main__":
    main()
