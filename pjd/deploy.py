"""为本项目的调试包部署已核对的游戏目录和启动文件。"""

import hashlib
import shlex
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from pjd import apk, config, features, generate, inputs, manifest, mount, phone

CHUNK = 64 << 20
ATLAS = "game/" + inputs.THUMBNAIL


@dataclass(frozen=True)
class File:
    name: str
    path: Path
    size: int
    sha256: str

    @property
    def separate(self):
        return self.size > CHUNK or self.name.endswith(".img") or self.name == ATLAS


def run(args):
    start = time.monotonic()
    cfg = config.load()
    generated = generate.generate(cfg, args.display)
    package = apk.build(cfg)
    base = mount.prepare(cfg) if "wide-sprites" in features.enabled(cfg.profile) else None
    target = phone.connect(cfg)
    deploy(target, package, cfg.build, sources(cfg, generated), launch=not args.no_launch, base=base)
    print(f"部署命令共 {time.monotonic() - start:.2f} 秒")


def sources(cfg, generated):
    rows = inputs.image_rows(cfg.profile)
    dlc, = (r["name"] for r in rows if "Yellow" in r["songs"].split("|"))
    files = {}
    for row in sorted(rows, key=lambda r: {"romfs": 0, dlc: 1}.get(r["name"], 2)):
        path = inputs.image_path(cfg.images, row)
        name = "game/" + path.relative_to(cfg.images).as_posix()
        size = int(row["bytes"])
        if path.stat().st_size != size:
            raise ValueError(f"{path} 与镜像清单的大小不符，请先核对输入")
        files[name] = File(name, path, size, row["sha256"])
    if member := inputs.thumbnail(cfg):
        path, digest = member
        files[ATLAS] = File(ATLAS, path, path.stat().st_size, digest)
    files["generated"] = generated
    return files


def deploy(target, package, work, folders, *, launch=True, base=None):
    with target.stage("核对文件和可用空间", 300):
        with ThreadPoolExecutor(1) as pool:
            local = pool.submit(inventory, folders)
            existing = remote_hashes(target, folders)
            files = local.result()
        todo = changed(files, existing)
        required = sum(f.size for f in todo) + package.stat().st_size
        if todo:
            required += min(CHUNK, max(f.size for f in todo)) + (1 << 20)
        free = target.available()
        if free < required:
            raise ValueError(f"手机空间不足，需要 {required} 字节，剩余 {free} 字节")
    with target.stage("安装调试包和创建目录", 180):
        target.install(package, probe=not launch)
    ordinary = [f for f in todo if f.name != ATLAS]
    if ordinary:
        with target.stage("推送和核对游戏文件", 2700):
            push(target, work, ordinary)
            # 大镜像在逐个改名前已经按清单核对。打包传输的目录在展开后复核。
            directories = {k: v for k, v in folders.items() if not isinstance(v, File)}
            remaining = changed({k: f for k, f in files.items() if k not in folders},
                                remote_hashes(target, directories))
            if remaining:
                raise ValueError(f"推送后 SHA-256 不符或缺少文件 {remaining[0].name}")
    if base is not None:
        with target.stage("部署原版底", 300):
            mount.publish(target, work, base, f"files/base/{base.name}")
    # 成员出现就会切换底键，须等新底完整发布。
    if atlas := [f for f in todo if f.name == ATLAS]:
        with target.stage("核对并启用自备小图", 300):
            push(target, work, atlas)
    print(f"手机 SHA-256 全部匹配 {len(files)} 份，本次推送 {len(todo)} 份", flush=True)
    if launch:
        with target.stage("启动游戏", 180):
            target.launch()


def inventory(folders):
    def describe(pair):
        name, path = pair
        return File(name, path, path.stat().st_size, manifest.digest(path))

    records = {}
    with ThreadPoolExecutor(6) as pool:
        for prefix, root in folders.items():
            if isinstance(root, File):
                records[prefix] = root
                continue
            items = ((f"{prefix}/{p.relative_to(root).as_posix()}", p) for p in root.rglob("*") if p.is_file())
            group = list(pool.map(describe, items))
            records.update((f.name, f) for f in group)
            print(f"{prefix} 共 {len(group)} 个文件，{sum(f.size for f in group)} 字节", flush=True)
    return records


def changed(files, remote):
    if ATLAS in remote and ATLAS in files and remote[ATLAS] != files[ATLAS].sha256:
        raise ValueError(f"手机 {ATLAS} 与本机摘要不符，保留现场")
    if extra := remote.keys() - files.keys():
        raise ValueError(f"手机目录多出文件 {min(extra)}，保留现场")
    return [f for name, f in files.items() if remote.get(name) != f.sha256]


def pending_thumbnail(target, base):
    """单独装底也要让手机能选中它，用已核过的底中同一份成员。"""
    path = base / "files/jp" / inputs.THUMBNAIL
    local = {ATLAS: File(ATLAS, path, path.stat().st_size, manifest.digest(path))} if path.is_file() else {}
    return changed(local, remote_file(target, ATLAS))


def remote_file(target, name):
    folder = shlex.quote(name)
    line = target.shell(f"[ -f {phone.ROOT}/{folder} ] || exit 0; cd {phone.ROOT} && "
                        f"sha256sum {folder}", timeout=270)
    return {name: line.split()[0]} if line else {}


def remote_hashes(target, folders):
    hashes = {}
    if "game/romfs.img" in folders and ATLAS not in folders:
        hashes.update(remote_file(target, ATLAS))
    for name, source in folders.items():
        target.cool()
        if isinstance(source, File):
            hashes.update(remote_file(target, name))
            continue
        folder = shlex.quote(name)
        # toybox 的 find -exec 在部分系统上超出参数长度会漏文件。限制每批 64 个路径。
        result = target.shell(f"[ -d {phone.ROOT}/{folder} ] || exit 0; cd {phone.ROOT} && "
                              f"find {folder} -type f -print0 | xargs -0 -r -n 64 sha256sum", timeout=270)
        for line in result.splitlines():
            digest, path = line.split(maxsplit=1)
            hashes[path] = digest
    return hashes


def push(target, work, todo):
    total = sum(f.size for f in todo)
    print(f"需传输 {len(todo)} 个文件，共 {total} 字节", flush=True)
    done = 0
    with tempfile.TemporaryDirectory(dir=work) as temp:
        piece = Path(temp, "piece")
        for group in batches(todo):
            if group[0].separate:
                push_large(target, piece, group[0])
            else:
                push_tar(target, piece, group)
            done += sum(f.size for f in group)
            print(f"推送 {done / 2**20:.1f} / {total / 2**20:.1f} MiB", flush=True)


def batches(files):
    group, size = [], 0
    for f in files:
        if f.separate:
            yield [f]
            continue
        if group and (size + f.size > CHUNK or len(group) == 1024):
            yield group
            group, size = [], 0
        group.append(f)
        size += f.size
    if group:
        yield group


def push_tar(target, piece, files):
    target.cool()
    with tarfile.open(piece, "w", format=tarfile.GNU_FORMAT) as bundle:
        for f in files:
            info = tarfile.TarInfo(f.name)
            info.size = f.size
            with f.path.open("rb") as src:
                bundle.addfile(info, src)
    target.push(piece, f"{phone.ROOT}/.pjdfa-transfer.tar")
    target.shell(f"cd {phone.ROOT} && tar -xf .pjdfa-transfer.tar && rm .pjdfa-transfer.tar", timeout=90)


def push_large(target, piece, f):
    # 分片只占用一个块的额外空间。断线后核实临时文件整段的摘要再续传。
    partial = f".pjdfa-{f.sha256}.part"
    dest = shlex.quote(f.name)
    folder = shlex.quote(Path(f.name).parent.as_posix())
    base = f"cd {phone.ROOT} && "
    result = target.shell(base + f"if [ -f {partial} ]; then stat -c %s {partial} && sha256sum {partial}; fi",
                          timeout=180)
    with f.path.open("rb") as src:
        resume = 0
        if result:
            size, digest, _ = result.split()
            if int(size) <= f.size and prefix_hash(src, int(size)) == digest:
                resume = int(size)
            else:
                src.seek(0)
        for pos in range(resume, f.size, CHUNK):
            target.cool()
            piece.write_bytes(src.read(CHUNK))
            target.push(piece, f"{phone.ROOT}/.pjdfa-chunk")
            op = ">>" if pos else ">"
            target.shell(base + f"cat .pjdfa-chunk {op} {partial} && rm .pjdfa-chunk", timeout=90)
    target.cool()
    if target.shell(base + f"sha256sum {partial}", timeout=270).split()[0] != f.sha256:
        raise ValueError(f"手机 SHA-256 与清单不符，未替换 {f.name}")
    target.shell(base + f"mkdir -p {folder} && mv {partial} {dest}")
    print(f"已核对 {f.name}，{f.size} 字节", flush=True)


def prefix_hash(src, size):
    sha = hashlib.sha256()
    for pos in range(0, size, CHUNK):
        sha.update(src.read(min(CHUNK, size - pos)))
    return sha.hexdigest()
