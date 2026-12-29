"""四类样本共用一套库，电脑和调试入口按完全相同的次序操作。"""

import hashlib
import json
import sys
from pathlib import Path


def changes(call, inputs, inspect):
    def import_group(variant):
        for entry in inputs:
            result = call("import", source=entry[variant], imported="2026-12-29T00:00:00Z")
            pack, = result["packs"]
            identity = entry["other_id" if variant == "other" else "id"]
            if result["rejected"] or pack["id"] != identity:
                raise ValueError(f"{variant} 导入身份错误，期望 {identity}")
            if variant == "new":
                if pack["result"] != "updated" or pack.get("updateRule") != entry["rule"]:
                    raise ValueError(f"{identity} 更新方式错误，实际 {pack.get('updateRule')}")
            elif pack["result"] != "imported":
                raise ValueError(f"{identity} 没有作为新包导入")

    def publish(stage):
        result = call("apply")
        inspect(stage, result["result"], call("list"))

    original = [e["id"] for e in inputs]
    other = [e["other_id"] for e in inputs]
    import_group("old")
    publish("old")
    for identity in original:
        call("disable", id=identity)
    publish("off")
    for identity in original:
        call("enable", id=identity)
    publish("on")
    import_group("other")
    call("order", order=other + original)
    publish("other")
    call("order", order=original + other)
    publish("back")
    for identity in other:
        call("delete", id=identity)
    import_group("new")
    publish("new")
    for identity in original:
        call("delete", id=identity)
    publish("deleted")


def worker(request):
    from tools.pack_run import Run, store
    from pjd import library_check

    run = Run(request)

    def call(op, **args):
        if op == "import":
            args.update(media=str(run.folder / "media"), available=16 << 30)
        if op == "apply":
            args["mounted"] = []
        result = run.call(op, **args)
        if op == "import":
            store(run.logs / (Path(args["source"]).name + ".json"), result)
        return result

    def inspect(stage, path, listing):
        folder = (run.root / path).parent
        active = [x["id"] for x in listing["packs"] if x["enabled"]]
        store(run.logs / (stage + ".json"), listing)
        store(run.logs / (stage + "-manager.json"), run.call("list", available=16 << 30))
        mapped = library_check.verify(folder, run.base.name, active)
        files = {k: hashlib.sha256(f.read_bytes()).hexdigest() for k, (f, _) in mapped.items()
                 if k.endswith("SEGAlogo_Attack_White_Ver.4.ogg")}
        roster = (folder / "tables/roster.tsv").read_text("utf-8")
        store(run.logs / (stage + "-files.json"), dict(logo=files, roster=roster, paths=len(mapped)))
        print(stage, len(mapped), len(roster.splitlines()), flush=True)

    changes(call, request["inputs"], inspect)


if __name__ == "__main__":
    worker(json.load(sys.stdin))
