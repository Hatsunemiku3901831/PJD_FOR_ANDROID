"""按配置核对 ExeFS 和镜像。已存在的镜像只读，缺失项才会创建。"""

import csv
import hashlib
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from pjd import config, romfs_image as image


def run(args):
    paths = config.load()
    rows = image_rows(paths.profile)
    prepare(paths, rows, check=args.check)
    print(f"通过 {len(rows)} 份镜像，共 {sum(int(row['bytes']) for row in rows)} 字节")


THUMBNAIL = "spr_sel_pvtmb.bin"


def thumbnail(cfg):
    """用户可选的自备明文成员。只读这一个文件，不枚举输入目录。"""
    path = cfg.inputs / THUMBNAIL
    if not path.exists():
        return None
    expected = json.loads((cfg.profile / "content-lock.json").read_text("utf-8"))["pieces"][THUMBNAIL]
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"{path} 的 SHA-256 与日版小图摘要不符")
    return path, actual


def image_rows(profile):
    with (profile / "images.tsv").open(encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(src, delimiter="\t"))
    mounts = json.loads((profile / "content-lock.json").read_text("utf-8"))["mounts"]
    expected = {name.split("/")[1].upper() for name in mounts if name.startswith("dlc/")}
    actual = {row["title"] for row in rows if row["name"] != "romfs"}
    names = {row["name"] for row in rows}
    if expected != actual or "romfs" not in names or len(names) != len(rows) or len(rows) != len(expected) + 1:
        raise ValueError(f"{profile / 'images.tsv'} 镜像清单不符，需要本体和 {len(expected)} 份 DLC，"
                         f"实际 {len(rows)} 行，标题差异 {sorted(expected ^ actual)}")
    return rows


def image_path(folder, row):
    name = row["name"]
    return folder / "romfs.img" if name == "romfs" else folder / "aoc" / f"{name}.img"


def prepare(paths, rows, *, check=False):
    verify_exefs(paths.exefs, paths.profile)
    sources = romfs_sources(paths, rows)
    present = [row for row in rows if image_path(paths.images, row).is_file()]
    _verify_all(paths.images, rows if check else present)
    if check or len(present) == len(rows):
        return

    missing = [row for row in rows if row not in present]
    paths.images.mkdir(parents=True, exist_ok=True)
    old = paths.old_images
    link = old and old.is_dir() and old.stat().st_dev == paths.images.stat().st_dev
    if link:
        try:
            _verify_all(old, rows)
        except (OSError, ValueError) as error:
            print(f"旧镜像未通过，改用散文件重建。{error}")
            link = False
    if not link:
        required = sum(int(row["bytes"]) for row in missing)
        free = shutil.disk_usage(paths.images).free
        if free < required:
            raise ValueError(f"{paths.images} 空间不足，需要 {required} 字节，可用 {free}")
    for row in missing:
        target = image_path(paths.images, row)
        target.parent.mkdir(parents=True, exist_ok=True)
        if link:
            target.hardlink_to(image_path(old, row))
            print(f"已链接 {target}")
        else:
            image.pack(sources[row["name"]], target, partial(verify_image, row=row))


def romfs_sources(paths, rows):
    return {row["name"]: _source(paths.game_root, paths.exefs.parent, row) for row in rows}


def _source(root, updated, row):
    base = row["name"] == "romfs"
    folder = (updated if base else root / "DLC" / row["title"]) / "RomFS"
    if not folder.is_dir():
        label = "本体" if base else "DLC " + row["name"]
        raise ValueError(f"缺少{label} 目录 {folder}")
    return folder


def verify_exefs(folder, profile):
    lock = json.loads((profile / "content-lock.json").read_text("utf-8"))
    lines = (profile / "game.tsv").read_text("utf-8").splitlines()
    build = next(line for line in lines if line.startswith("build\t" + profile.parent.name + "\t"))
    _, _, version, *fields = build.split("\t")
    if not folder.is_dir():
        raise ValueError(f"版本不对，要 {version}，缺少 {folder}")
    modules = dict(field.split("=") for field in fields)
    for name, expected in {**modules, "rtld": lock["rtld"], "main.npdm": None}.items():
        path = folder / name
        if not path.is_file():
            raise ValueError(f"缺少文件 {path}，需要 {version} 的 ExeFS")
        with path.open("rb") as src:
            if expected is not None:
                header = src.read(80)
                actual = header[64:80].hex()
                if header[:4] != b"NSO0" or actual != expected:
                    raise ValueError(f"{path} 版本不对，要 {version}，实际 {header[:4]!r} build ID {actual}，"
                                     f"需要 NSO0 build ID {expected}")
                src.seek(0)
            digest = hashlib.file_digest(src, "sha256").hexdigest()
        print(f"{name} SHA-256 {digest}")
        if name == "main" and digest != lock["main"]:
            raise ValueError(f"{path} SHA-256 {digest}，需要 {lock['main']}")


def _verify_all(folder, rows):
    with ThreadPoolExecutor(max_workers=8) as pool:
        jobs = [pool.submit(verify_image, image_path(folder, row), row) for row in rows]
        for job in jobs:
            job.result()


def verify_image(path, row):
    if not path.is_file():
        raise ValueError(f"缺少镜像 {path}，需要 {row['bytes']} 字节")
    size = path.stat().st_size
    if size != int(row["bytes"]):
        raise ValueError(f"{path} 大小不符，需要 {row['bytes']} 字节，实际 {size}")
    head, index = image.read_table(path)
    actual = hashlib.sha256(head + index).hexdigest()
    if actual != row["index"]:
        raise ValueError(f"{path} 索引摘要 {actual}，需要 {row['index']}")
    with path.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    if digest != row["sha256"]:
        raise ValueError(f"{path} SHA-256 {digest}，需要 {row['sha256']}")
    print(f"通过 {path.name} {size} 字节，索引 {actual}，SHA-256 {digest}", flush=True)
