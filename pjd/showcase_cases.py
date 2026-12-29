"""D2 的选曲目标和画面判据。运行号只用于定位，不能代替包身份和原号。"""

from dataclasses import dataclass

from pjd import movie_motion
from pjd.work_verify import require

SKY = "For The Sky mod"
RESTORE = "Restore Cut Songs"
HYPER = "Hyperbole Song Pack"
X = "X Song Pack"
CORE = "EdenProject_Core"
GREEN = "Green Peony"
BAD = "bad-movies"
REASONS = {900: "影片的声音不是 AAC", 901: "影片其实是 MOV", 902: "影片的时间写法放不了"}


@dataclass(frozen=True)
class Case:
    package: str
    original: int
    background: str
    difficulty: str = "Hard"
    codec: str = ""


CASES = {
    "still": Case(RESTORE, 19, "cover"),
    "sky": Case(SKY, 4130, "movie", "Extreme", "vp9"),
    "ex": Case(HYPER, 133, "movie", "ExExtreme", "h264"),
    "uhd": Case("EdenClubMixPack", 1298, "movie", codec="vp9"),
    "restore": Case(RESTORE, 27, "cover"),
    "trio": Case("EdenF2ndPack", 701, "3d", codec="vp9"),
    "screen": Case(X, 800, "3d", codec="vp9"),
    "x809": Case(X, 809, "3d"),
    "x829": Case(X, 829, "3d"),
    "core": Case("EdenEditPVPack", 1216, "3d"),
    "without": Case("EdenEditPVPack", 1216, "cover"),
    "green": Case(GREEN, 266, "3d"),
    **{str(pv): Case(BAD, pv, "cover") for pv in REASONS},
}
DOUBLE = ("restore", "trio", "screen", "green")


def locate(case, identity, listing, receipt=None):
    require(not listing["pending"] and not listing["bootError"], "还没有应用或有启动错误")
    found = [p for p in listing["packs"] if p["id"] == identity and p["enabled"]]
    require(len(found) == 1, f"{case.package} 未唯一启用")
    pack = found[0]
    if case.package == GREEN:
        rows = [r for r in pack["costumes"] if r["status"] == "ok" and r["title"] == "绿牡丹"]
        require(len(rows) == 1, "没有绿牡丹")
        if receipt is None:
            hair = [i for i in pack["items"] if i["status"] == "ok" and i["bind"] == rows[0]["id"]]
        else:
            hair = [i for i in pack["items"] if i["status"] == "ok" and i["original"] == 1893
                    and i["slot"] is not None]
        require(len(hair) == 1, "没有配套发型")
        return case.original, case.background
    if case.package == X:
        bad = {s["original"] for s in pack["songs"] if s["status"] == "rejected" and "主音轨损坏" in s["reason"]}
        require(bad == {807, 817} and sum(s["status"] == "ok" for s in pack["songs"]) == 30,
                "X 包应仅拒收主音轨损坏的 807 和 817")
    pv = case.original
    matches = [s for s in pack["songs"] if s["original"] == pv and s["status"] == "ok"]
    require(len(matches) == 1, f"没有唯一生效的原号 {pv}")
    row = matches[0]
    # 管理器传入可用空间，列表因此只返回显示字段。身份与谱面另取同包导入回执。
    source = row
    if receipt is not None:
        require(receipt["id"] == identity, "导入回执与包身份不同")
        source, = [s for s in receipt["songs"] if s["original"] == pv]
    detail = listing["pv"][source["id"]]
    shown = detail["shown"]
    notes = "\n".join(detail["notes"])
    if pv == 1298 and shown == "cover":
        require("影片" in notes, "4K 退回没有影片说明")
    else:
        require(shown == case.background, f"{pv} 应为 {case.background}，实际 {shown}")
        if case.codec and receipt is None:
            info = row["selectedMovie"]["info"]
            require(info["codec"] == case.codec, f"{pv} 影片编码不符")
            if pv == 1298:
                require((info["width"], info["height"]) == (3840, 2160), "1298 不是 4K")
            if pv == 701:
                require(info["height"] == 1080 and 59 <= 1000 * info["frames"] / info["milliseconds"] <= 61,
                        "701 影片应为 1080p 60 帧")
    if pv == 133:
        require([(c["difficulty"], c["edition"]) for c in source["charts"].values()] == [("extreme", 1)],
                "133 应只有 EX EXTREME")
    if pv in REASONS:
        require(REASONS[pv] in notes, f"{pv} 没有指出 {REASONS[pv]}")
    if pv == 27:
        require("PV027_MCA00_16_00" in notes, "27 未报告缺动作")
    require(type(row["slot"]) is int, f"{pv} 没发号")
    return row["slot"], shown


def motion(frames, expected):
    require(len(frames) >= 6, "画面取证不足六张")
    value = movie_motion.difference(frames)
    require((value > movie_motion.THRESHOLD) == expected, f"画面动静不符，差值 {value:g}")
    return value
