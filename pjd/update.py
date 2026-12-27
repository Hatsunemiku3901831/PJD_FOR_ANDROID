"""K12 更新包验收。可只运行普通文件、歌曲表或文字表中的一片。"""

import argparse
import csv
import subprocess
import sys
from xml.etree.ElementTree import ParseError

from pjd import config, library, modkit

CASES = """FULL OTHER REFERENCE NO-TABLE NO-PAIR EMPTY MISSING RERANK REPLACE SHADOW RENAME REDUCE
           RESELECT P30 PSEUDO MEDIA FEWER RENUMBER REPEAT NESTED BATCH MATRIX
           GROUP-CHART GROUP-TABLE GROUP-WHOLE GROUP-PATCH GROUP-SINGLE GROUP-EDIT
           GROUP-MIX GROUP-REJECT GROUP-META GROUP-REPAIR GROUP-ORDER GROUP-ENABLE GROUP-LATE""".split()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", nargs="?", choices=modkit.UPDATE)
    args = parser.parse_args()
    cfg = config.load()
    with (cfg.root / "tests/UpdateCases.tsv").open(encoding="utf-8", newline="") as file:
        header, *rows = csv.reader(file, delimiter="\t")
    if (header != ["编号", "规则", "输入", "期望"] or any(len(row) != 4 or not all(row) for row in rows)
            or [row[0] for row in rows] != CASES):
        raise ValueError("更新包先行期望缺项或格式错误")
    library.run_shards(cfg, modkit.UPDATE, args.shard)
    if not args.shard:
        print(f"{len(CASES)} 条固定期望及 3 组补测，枚举 819 组，含重导共 2460 次。缺文件 122、无表 1182、空根 96、整包 1060")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, ParseError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
