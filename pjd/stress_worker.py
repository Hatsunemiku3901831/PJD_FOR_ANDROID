"""D4 仅电脑。在 WSL 临时库逐项调用正式命令。"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from pjd import library_check
from pjd.library_check import require
from tools.pack_run import store


def inventory(folder):
    files = {}
    for path in folder.rglob("*"):
        if path.is_file():
            with path.open("rb") as stream:
                files[path.relative_to(folder).as_posix()] = hashlib.file_digest(stream, "sha256").hexdigest()
    return files


def main():
    task = json.load(sys.stdin)
    lab = Path(task["lab"])
    root = Path(task["work"])
    baseline = Path(task["base"])
    for row in task["cases"]:
        if "path" not in row:
            continue
        case = row["case"]
        area = root / case
        mods, media = area / "mods", area / "media"
        mods.mkdir(parents=True)
        media.mkdir()
        result = exercise(task, row, mods, media, baseline, lab)
        store(lab / (case + "-state.json"), result)
        print(case, result, flush=True)


def exercise(task, row, mods, media, baseline, lab):
    case = row["case"]
    usage = []

    def call(operation, tag, **params):
        request = dict(base=str(baseline), mods=str(mods), media=str(media), **params)
        meter = mods.parent / "time"
        status = subprocess.run(["/usr/bin/time", "-o", meter, "-f", "%e %M", task["exe"], "call",
                                 "device-" + operation], capture_output=True, input=json.dumps(request).encode(),
                                timeout=600, check=True)
        seconds, peak = meter.read_text().split()
        require(int(peak) <= 524288, f"{case} 内核超过 512 MiB")
        usage.append((float(seconds), int(peak)))
        (lab / f"{case}-{tag}.json").write_bytes(status.stdout)
        return json.loads(status.stdout)

    def receive(source, tag, available=8 << 30):
        return call("import", tag, source=task["sources"] + "/" + source, available=available,
                    imported="2026-12-29T00:00:00Z")

    def publish(tag, ids):
        reply = call("apply", tag, mounted=[])["ok"]
        layer = (mods / reply["result"]).parent
        library_check.verify(layer, baseline.name, ids)
        return inventory(layer)

    if row["result"] in ("unchanged", "space"):
        good = receive("good.zip", "before")["ok"]["packs"][0]["id"]
        publish("seed", [good])
    before = inventory(mods)
    result = receive(row["path"], "import", (1 << 20) if case == "small" else 8 << 30)
    after = inventory(mods)
    evidence = dict(unchanged=before == after, outside=sorted(x.name for x in mods.parent.iterdir()
                                                           if x.name not in ("mods", "media", "time")),
                    tmp=list(inventory(mods / "tmp")))
    if case == "overflow":
        ids = [p["id"] for p in result["ok"]["packs"]]
        first = publish("first", ids)
        second = publish("second", ids)
        evidence["repeat"] = first == second
        call("list", "manager", available=8 << 30)
    elif row["result"] in ("unchanged", "space"):
        again = receive("recovery.zip", "recovery")
        evidence["recovered"] = again.get("ok", {}).get("packs", [{}])[0].get("result") == "imported"
    evidence.update(seconds=round(sum(x for x, _ in usage), 2), peak=max(p for _, p in usage))
    return evidence


if __name__ == "__main__":
    main()
