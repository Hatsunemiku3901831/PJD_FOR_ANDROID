"""检查所有可达提交、暂存区和当前公开文件。只报告类别和文件名。"""
import ast
import fnmatch
import getpass
from hashlib import sha256
import re
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
MAGIC = (b"NSO0", b"NCA3", b"PFS0", b"HFS0", b"DMROMFS1", b"DMSV", b"CRID", b"FArC", b"FArc", b"FARC")
# 目前没有要随仓库发布的带格式头样本。将来按路径和内容摘要逐份审核。
KEY = re.compile(rb"(?im)^[ \t]*[a-z0-9_]*(?:key|kek|source|seed|master|secret|mariko|tsec|bis|device|aes|eticket)"
                 rb"[a-z0-9_]*[ \t]*[:=][ \t]*[0-9a-f]{32}(?:[0-9a-f]{32})?\b")
PEM = re.compile(rb"-----BEGIN (?:[A-Z0-9 ]*PRIVATE KEY|[A-Z0-9 ]*CERTIFICATE|PKCS7|PKCS12)-----")
DER = re.compile(rb"^\x30\x82..(?:\x30\x82..(?:\xa0|\x02)|\x02\x01[\x00-\x03](?:\x30|\x02|\x04))", re.S)
LOCAL = re.compile(r"(?i)(?:^|/)(?:(?:plans?|handoff2?)\.md$|local/|private/|docs/handoffbackup/)")
DRIVE = rb"(?<![a-z0-9])[a-z]:[\\/]+(?!/)"
UNIX = rb"/(?:home|Users)/[^/\s\0]+/|/mnt/[a-z]/"
PATH = re.compile(DRIVE + b"|" + UNIX, re.I)
# 盘符之后要有可读的开头，或至少一层完整目录。Unix 前缀自身已能辨认。
COMPONENT = rb'(?:[\w. -]{2,}|[^\x00-\x1f<>:"/\\|?*]{1,255}[\\/])'
BINARY_PATH = re.compile(DRIVE + COMPONENT + b"|" + UNIX, re.I)
# 网址路径段不是本机目录。后接冒号的段可能是盘符，不遮。
URL = re.compile(rb"https?://[\w.-]+(?::\d+)?(?![\w.:-])(?:/[\w.~%+@-]+(?![\w.~%+@:-]))*", re.I)
LINK = re.compile(rb"\]\(([^)\n]+)\)")
VENDOR = re.compile(r"^((?:.*/)?(?:third_party|Vendor)/[^/]+)/")
ADDRESS_TABLES = {"hooks.tsv", "hooks-android.tsv", "display.tsv", "patches.py"}


# 已逐行核过的上游示例、系统字体默认值和路径反例。仅这些原样文件免路径误报。
EXAMPLES = {
    # 上游翻译器带的四个二进制内有其原作者或构建服务器的调试路径。
    "native/runtime/nxnative/dm/gfx/tools/dmsh_xlate_bin/System.CodeDom.dll": "5aec78c69334fc1cd1c926f4a9c857260dd2e03ff1739e96def1d68296b86b8b",
    "native/runtime/nxnative/dm/gfx/tools/dmsh_xlate_bin/Gommon.dll": "1648a882b8986d660e8e0063445c41abb0641fe57edc49143af165c3f00f2bd7",
    "native/runtime/nxnative/dm/gfx/tools/dmsh_xlate_bin/MsgPack.dll": "c7fe37ad67035bffbb634a497847a94496b96de755d42bbce1a3518cac0dd889",
    "native/runtime/nxnative/dm/gfx/tools/dmsh_xlate_bin/dmsh_xlate.pdb": "dfa4e5631dd5b2473fe3b3d873e5600139955c080f30ae44debe99f75e6db264",
    "native/runtime/nxnative/dm/third_party/ryujinx/src/Ryujinx.Common/Configuration/AppDataManager.cs": "bffe2a3055f10dd03d9242b3cdbb9db45efc8fb3baf97789793cc3aca9458ed0",
    "modkit/Tests/PJDModKitTests/PrimitiveTests.swift": "e8ed9480576054802fec918d039ab5d653834af76a187f6b1bfee916f986a1b6",
    "modkit/Tests/PJDModKitTests/SongTests.swift": "374238c5e7208988d99a33f02eddb7f4fd9d25b2699728ddaaa863a9214e5ec3",
    "native/runtime/docs/DEVELOPMENT_GUIDE.md": "f228bf61a68ee4ba475e31b5846f9e0889ddaba2d5b367418127fd512cda47cf",
    "native/runtime/nxnative/dm/gfx/tools/shader_split.py": "e3b734eeb936a0faae5d52fd3b2d1af54859d19d88d4a9cfcb7fdeab106ae023",
    "native/runtime/porter/pipeline.py": "771b68dde4af02f9029acc7a529af166d32683df76a712834109fa0bf312d137",
    "native/runtime/tests/test_codekey.py": "1040d74fb4cf4564646c96205ed29c0fab5520b6d8f42a427d447588ea7549c2",
    "native/runtime/tests/test_gui_setup.py": "cdaa54e5bec27c6a2522720847f0715f9c33caaa616a7bdc8137146dc92a83f0",
    "native/third_party/sqlite/sqlite3.c": "d16663a4682aed21b2e595c68d94758b94c1efba655636093cf18f12b4c1df5a",
    "native/third_party/sqlite/sqlite3.h": "40f64c4288bb9ec835d5f8926bfcbb610e715af625d4041a4d82beaaa3945ed6",
    "tests/test_library_check.py": "67c55c2421d9cfdcd9937e7bcfc59b5a1887810be95b33f160664225801bacb7",
    "tests/test_modules.py": "83502fb9ff7d4213c997bf195424cbe20afbd23527c60436aaab5b52731fb740",
}


def git(root, *args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=root)


def originals(name, data):
    """原字节列按记录类型读取。补丁表只解析语法树，不执行历史源码。"""
    sizes = []
    if name == "patches.py":
        for node in ast.parse(data).body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "CUTS":
                for group in node.value.values:
                    for entry in group.elts:
                        src = entry.elts[1]
                        if isinstance(src, ast.Constant):
                            sizes.append(len(bytes.fromhex(src.value)))
                        elif isinstance(src, ast.Call) and src.func.id in ("call", "words"):
                            sizes.append(4 if src.func.id == "call" else 4 * len(src.args))
                        else:
                            raise ValueError("未知原字节写法")
    else:
        for row in data.decode("utf-8-sig").splitlines():
            if not row or row.startswith("#"):
                continue
            fields = row.split("\t")
            if name == "display.tsv" and fields[0] == "name":
                continue
            value = fields[4 if name == "display.tsv" or fields[0] == "observe" else 3].strip('"')
            if value:
                sizes.append(len(bytes.fromhex(value)))
    return len(sizes), any(size > 16 for size in sizes)


def content(path, data):
    if data.startswith(MAGIC) or data[512:516] == b"NCA3":
        return "游戏格式头", 0
    if data.startswith((b"\xfe\xed\xfe\xed", b"\xce\xce\xce\xce", b"openssh-key-v1\0")) or DER.match(data):
        return "私钥、证书或密钥库", 0
    if b"-----BEGIN" in data and PEM.search(data):
        return "私钥或证书", 0
    keys = data.removeprefix(b"\xef\xbb\xbf")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        keys = data.decode("utf-16", errors="replace").encode()
    if (b"=" in keys or b":" in keys) and KEY.search(keys):
        return "密钥赋值", 0
    if path.startswith("profiles/") and Path(path).name in ADDRESS_TABLES:
        try:
            count, bad = originals(Path(path).name, data)
            return ("原字节超过 16" if bad else ""), count
        except (ValueError, IndexError, AttributeError, SyntaxError):
            return "无法核对原字节", 0
    return "", 0


def binary_views(data):
    yield data
    for encoding in ("utf-16-le", "utf-16-be"):
        for offset in (0, 1):
            yield data[offset:].decode(encoding, errors="replace").encode()


def history(root):
    if git(root, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("浅克隆不能证明全部历史")
    # rev-list --objects 只给同一对象一个名字。逐提交取新增和修改，改名按删加处理，合并逐父比较。
    pairs = defaultdict(set)
    raw = git(root, "log", "--all", "HEAD", "--raw", "--root", "-m", "--no-renames",
              "--no-abbrev", "--format=", "--diff-filter=AMT", "-z").split(b"\0")[:-1]
    for meta, path in zip(raw[::2], raw[1::2], strict=True):
        pairs[meta.split()[3]].add(path.decode())
    for record in git(root, "ls-files", "-s", "-z").split(b"\0")[:-1]:
        meta, path = record.split(b"\t", 1)
        pairs[meta.split()[1]].add(path.decode())
    return pairs


def read_batch(root, pairs, ids):
    errors = []
    with subprocess.Popen(["git", "--no-replace-objects", "cat-file", "--batch"], cwd=root,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        for oid in ids:
            proc.stdin.write(oid + b"\n")
            proc.stdin.flush()
            header = proc.stdout.readline().split()
            if header[1] != b"blob":
                raise ValueError("历史中缺少文件对象 " + oid.decode()[:12])
            data = proc.stdout.read(int(header[2]))
            if proc.stdout.read(1) != b"\n":
                raise ValueError("未完整读取文件对象")
            for path in pairs[oid]:
                reason, _ = content(path, data)
                if reason:
                    errors.append(f"历史或暂存 {path} {oid.decode()[:12]} {reason}")
        proc.stdin.close()
        if proc.wait():
            raise ValueError("历史读取失败")
    return errors


def licenses(paths, root):
    # 登记表以代码所在目录为第一列，许可文件本身也必须进入版本库。
    table = (root / "THIRD-PARTY.md").read_text("utf8") if "THIRD-PARTY.md" in paths else ""
    table = table.partition("## 发布许可索引")[2].partition("\n## ")[0]
    rows = re.findall(r"^\| `([^`|]+)` \| ([^|\n]+) \| ([^|\n]+) \|$", table, re.M)
    registered = set()
    for source, title, files in rows:
        registered.add(source)
        targets = re.findall(r"\]\(([^)]+)\)", files)
        if not targets or any(p not in paths or not (root / p).stat().st_size for p in targets):
            yield f"{source} 缺许可文件"
    for path in sorted(paths):
        match = VENDOR.match(path)
        if match and match[1] not in registered:
            yield f"{path} 缺登记、缺许可索引"
            registered.add(match[1])
    headers = {"stb_image.h", "stb_image_write.h", "tinyexr.h"}
    for path in sorted(paths):
        if path.startswith("native/runtime/nxnative/dm/third_party/flip/tool/") and Path(path).name in headers:
            if path not in registered:
                yield f"{path} 缺登记"
        if path.endswith(".dll") and "/dmsh_xlate_bin/" in path and not path.endswith(
                ("Humanizer.resources.dll", "dmsh_xlate.dll", "Spv.Generator.dll",
                 "Ryujinx.Common.dll", "Ryujinx.Graphics.Shader.dll")) and path not in registered:
            yield f"{path} 缺登记"
    for source in ("native/runtime/nxnative", "modkit", "android/gradle/wrapper", "features/zh-hans",
                   "Swift", "ICU", "PJDAndroid", "Kotlin", "native/runtime/nxnative/dm/android/shaders/sr.frag",
                   "native/runtime/nxnative/dm/gfx/nvn/include/nvn.h", "native/runtime/nxnative/dm/gfx/nvn/nvn_tex.c",
                   "native/runtime/nxnative/dm/tools/tt_dat/Lzham.cs", "native/runtime/nxnative/dm/third_party/ryujinx/src/Spv.Generator",
                   "native/runtime/nxnative/dm/third_party/libadrenotools/lib/linkernsbypass"):
        if source not in registered:
            yield f"{source} 缺登记"


def scan(root, username):
    pairs = history(root)
    errors = []
    paths = {p.decode() for p in git(root, "ls-files", "-co", "--exclude-standard", "-z").split(b"\0")[:-1]
             if (root / p.decode()).is_file()}
    ignore = (root / ".gitignore").read_text("utf8")
    patterns = [s for s in ignore.splitlines() if s.startswith("*.") and s != "*.py[cod]"]
    for path in paths.union(*pairs.values()):
        if LOCAL.match(path) or any(fnmatch.fnmatchcase(path.lower(), pat) for pat in patterns):
            errors.append(f"受限路径 {path}")
    errors.extend(licenses(paths, root))
    count = 0
    user = re.escape(username.encode())
    account = re.compile(rb"(?i)(?:author|username|user|owner|login)[ \t]*[:=][ \t]*" + user + rb"\b")
    for path in sorted(paths):
        data = (root / path).read_bytes()
        reason, sites = content(path, data)
        count += sites
        if reason:
            errors.append(f"当前 {path} {reason}")
        binary = b"\0" in data
        views = binary_views(data) if binary else (data,)
        pattern = BINARY_PATH if binary else PATH
        if any(pattern.search(URL.sub(b"\0", view)) or account.search(view) for view in views):
            raw = data if binary else data.replace(b"\r\n", b"\n")
            if sha256(raw).hexdigest() != EXAMPLES.get(path):
                errors.append(f"当前 {path} 本机路径或用户名")
        if path.endswith(".md"):
            for target in LINK.findall(data):
                link = unquote(target.decode()).replace("\\", "/").split("#")[0]
                if "://" not in link and LOCAL.search(link):
                    errors.append(f"当前 {path} 内部文档链接")
    ids = sorted(pairs)
    with ThreadPoolExecutor(2) as pool:
        for found in pool.map(lambda part: read_batch(root, pairs, part), [ids[::2], ids[1::2]]):
            errors.extend(found)
    return sorted(set(errors)), count, len(ids)


if __name__ == "__main__":
    findings, sites, blobs = scan(ROOT, getpass.getuser())
    print(f"历史和暂存区共 {blobs} 个文件对象，当前地址表核对 {sites} 处原字节")
    for finding in findings:
        print(finding)
    raise SystemExit(bool(findings))
