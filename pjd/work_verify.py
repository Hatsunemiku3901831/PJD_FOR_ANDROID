"""独立核对自制库、应答和工作进程的内存。"""

import hashlib
import io
import json
import re
import struct
import tarfile
from pathlib import PurePosixPath
from zipfile import ZipFile

from pjd.apk import ABI, WORK_LIBRARIES
from pjd.memory import breakdown


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def library(raw):
    """手机只打包原始文件。电脑逐个计算 SHA-256，根目录的 tmp/ 不入清单。"""
    result = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as archive:
            for item in archive:
                path = PurePosixPath(item.name)
                if item.isdir() or path.parts[0] == "tmp":
                    continue
                require(item.isfile(), f"自制库有异常文件 {path}")
                result[str(path)] = hashlib.file_digest(archive.extractfile(item), "sha256").hexdigest()
    except tarfile.TarError as error:
        raise ValueError("未取到完整的自制库") from error
    return result


def reply(data, expected):
    doc = json.loads(data)
    if expected == "ok":
        require(set(doc) == {"ok"}, f"调用失败 {doc.get('error')}")
        return doc["ok"]
    require(set(doc) == {"error"} and set(doc["error"]) == {"code", "message"}, f"应返回 {expected}")
    error = doc["error"]
    require(error["code"] == expected, f"期望 {expected}，实际 {error}")
    if expected == "space":
        require(re.fullmatch(r"剩余空间不足，需要 [1-9][0-9]* 字节，可用 0 字节", error["message"]), f"提示不符 {error}")
        return error
    wording = {
        "cancelled": ["已取消"],
        "interrupted": ["上次的导入没有做完"],
        "crash": ["处理《pack.zip》时出错，已停下，原来的内容没有变"],
        "blocked": ["连续两次", "点按重试"],
    }
    require(all(text in error["message"] for text in wording[expected]), f"提示不符 {error}")
    return error


def memory(meminfo, fdinfo):
    row = breakdown(meminfo, fdinfo)
    return dict(dirty=row["private_dirty_kib"], clean=row["private_clean_kib"], swap=row["swap_pss_kib"],
                buffers=row["dmabuf_kib"], total=row["corrected_kib"])


def library_ranges(apk):
    """未提取的库直接映射 APK，偏移按本地文件头长度计算，含对齐填充。"""
    ranges = {}
    with ZipFile(apk) as archive, apk.open("rb") as raw:
        for name in WORK_LIBRARIES:
            info = archive.getinfo(f"lib/{ABI}/{name}")
            raw.seek(info.header_offset + 26)
            size, extra = struct.unpack("<HH", raw.read(4))
            start = raw.tell() + size + extra
            ranges[name] = range(start, start + info.file_size)
    return ranges


def mapped(maps, apk_path, ranges):
    found = set()
    rows = re.findall(r"^[0-9a-f]+-[0-9a-f]+ ([-rwxsp]{4}) ([0-9a-f]+) \S+ \d+[ \t]*(.*)$", maps, re.M)
    require(rows, "无法读取应用的内存映射")
    for permissions, offset, path in rows:
        if "x" not in permissions:
            continue
        for name, span in ranges.items():
            if path.endswith("/" + name) or (path == apk_path and int(offset, 16) in span):
                found.add(name)
    return found
