"""工程路径。副本共用主目录的输入、参考和镜像，独立保存其余产物。"""

from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from pjd.toolchain import TOOLS

ROOT = Path(__file__).resolve().parents[1]
PROFILE, = (path.parent for path in ROOT.glob("profiles/*/*/game.tsv"))
KEYS = {"main", "gameRoot", "mods", "oldImages", "releaseStoreFile", "releaseKeyAlias",
        "releaseStorePassword", "releaseKeyPassword", *TOOLS}


@dataclass(frozen=True)
class Paths:
    root: Path
    main: Path
    game_root: Path
    mods: Path
    old_images: Path | None
    tools: dict[str, Path | PurePosixPath]
    profile: Path = PROFILE

    @property
    def images(self):
        return self.main / "private/build/images"

    @property
    def inputs(self):
        return self.main / "private/inputs"

    @property
    def reference(self):
        return self.main / "private/reference"

    @property
    def build(self):
        return self.root / "private/build"

    @property
    def logs(self):
        return logs(self.root)

    @property
    def exefs(self):
        return self.game_root / self.profile.parent.name / "ExeFS"

    def executable(self, name):
        return self.tools[name] / TOOLS[name].files[0]


def logs(root=ROOT):
    return root / "private/logs"


def locations(root, values):
    return {name: PurePosixPath(values.get(name, tool.home)) if name in ("swift", "ndkSwift")
            else root / values.get(name, tool.home) for name, tool in TOOLS.items()}


def load(root=ROOT):
    path = root / "local.properties"
    if not path.is_file():
        raise ValueError(f"缺少 {path}，请按 docs/SETUP.md 建立")
    values = _read(path)
    for key in ("gameRoot", "mods"):
        if not values.get(key):
            raise ValueError(f"{path} 缺少 pjd.{key}，请参照 docs/SETUP.md")
    main = (root / values.get("main", ".")).resolve()
    if "main" in values and not all((main / file).is_file() for file in ("Harness.md", "upstream.json")):
        raise ValueError(f"{path} 的 pjd.main 不是项目主目录 {main}")
    return Paths(root, main, root / values["gameRoot"], root / values["mods"],
                 root / values["oldImages"] if values.get("oldImages") else None, locations(root, values))


def _read(path):
    values = {}
    for number, line in enumerate(path.read_text("utf-8-sig").splitlines(), 1):
        key, sep, value = line.partition("=")
        key = key.strip()
        if not key.startswith("pjd."):
            continue
        name = key[4:]
        if name not in KEYS or not sep or (name == "main" and not value.strip()):
            raise ValueError(f"{path}:{number} 无法识别的配置项 {key}" if sep else f"{path}:{number} 缺少等号")
        if not name.startswith("release"):
            values[name] = value.strip()
    return values
