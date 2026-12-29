"""仅在 WSL，用独立空库应用十四个 Eden 曲包和 Core。"""

import json
import sys
from pathlib import Path

from pjd import library_check
from tools import pack_files
from tools.pack_run import Run, store


def main():
    request = json.load(sys.stdin)
    run = Run(request)
    ids = run.install(request["sources"])
    for pack in run.call("list")["packs"]:
        if not pack["enabled"]:
            run.call("enable", id=pack["id"])
    run.call("order", order=list(ids.values()))
    run.apply("eden")
    folder = Path(run.results["eden"]["folder"])
    store(run.logs / "manager.json", run.call("list", available=16 << 30))
    store(run.logs / "closure.json", pack_files.verify(folder, run.base, list(ids.values())))
    paths = library_check._read_map(folder)
    (run.logs / "paths.txt").write_text("\n".join(paths), "utf-8")
    (run.logs / "merged.txt").write_bytes(paths[pack_files.MAIN][0].read_bytes())
    (run.logs / "stock.txt").write_bytes((run.base / "files/rom" / pack_files.MAIN[1:]).read_bytes())


if __name__ == "__main__":
    main()
