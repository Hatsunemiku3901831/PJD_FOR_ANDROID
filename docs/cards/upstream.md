# 接新的上游（upstream）

**范围** 怎样接 NX2Android 和 PJDIOS 的新版本，怎样换成方案一。

**现状** 【实，仅电脑】已在临时克隆里演练两个上游的更新。正式基线仍是下表的两个提交。

## 原理

每次把上游某个提交里要用的文件做成一个快照，像普通分支一样合并进来。只有两边改了同一处才要手工解决。取哪些文件、放到哪里，写在 [upstream.json](../../upstream.json)。

| 上游 | 放到哪里 | 起点 |
| --- | --- | --- |
| `nx2android` | `native/runtime`，共 1530 个文件 | `edb8b502185b` |
| `pjdios` | `modkit`、`native/eden`、`native/devmods`、`features`、`profiles`，共 396 个文件 | `ba4bea40bd6b` |

`native/devmods` 只有三个头文件，来自 PJDIOS 的 `native/apple/devmods/`：`host/PJDRoster.h`、`host/PJDNames.h`、`nvn/PJDFontTable.h`。各归哪张卡，看成绩、衣装、歌词三张卡。

## 命令

`<副本>` 是上游仓库在本机的 Git 目录，新克隆的都放 `private/upstream/`。工具只读它，不改它。

| 命令 | 做什么 |
| --- | --- |
| `python -B tools/upstream.py check <名> <副本> <提交>` | 试合并列出冲突，NX2Android 还查开关和日志。不改仓库 |
| `python -B tools/upstream.py take <名> <副本> <提交>` | 真的合并，停在提交以前。工作树必须干净，没跟踪的文件也算 |
| `python -B tools/upstream.py thin <名> <副本>` | 我们的改动能不能打到完整的上游上。不编译 |
| `python -B tools/upstream.py delta` | 改过的文件登记了没有，超没超限。`delta` 门就是它 |

注意：
- `check` 和 `take` 都必须写提交号，不写就只打印用法。查 PJDIOS 的新版，先用 `git --no-optional-locks -C <副本> rev-parse HEAD` 取它现在的提交。
- 记过基线后，两个命令都会先查候选是否包含基线。不同分支会列出各自独有的提交数，副本缺旧提交时会提示补全历史，仓库有问题则保留 Git 报错。工具不代合。
- `check` 读试合后的临时树。退出码 1 表示拒绝或冲突，2 表示无文本冲突但缺开关或日志。对照应用、调试入口和 `android.tsv` 的 `env` 行，只认 `settings.tsv` 首列。记录脚本依赖的长帧、挂起、按键、影片、存档和演奏等格式见工具开头。解决冲突后用 `python -B -m unittest tests.test_upstream` 重查工作树。
- `take` 以后用普通的 `git commit` 提交。不许压成一个提交，也不许变基，不然下次认不出上次的快照。浅克隆也不行。
- NX2Android 的本机目录只读，不能在里面 `git fetch`。要新版本时，另外克隆一份裸仓库到 `private/upstream/`，在那里更新。

## 改动的规矩

- 改过的每个文件，在 [DELTA.tsv](../../DELTA.tsv) 登记一行：路径、类型、卡号、原因、能不能提给上游。
- **新加的文件也要登记**，只要放在上表的目录里。例如 `features/autoplay`、`profiles` 里的安卓配置、`modkit` 里的安卓实现。
- `native/runtime` 有上限：改动的文件不超过 17 个，加不超过 200 行，删不超过 30 行。新文件的名字以 `ext_` 开头，不计入这三项。
- 只插行，一处一两句调用，逻辑放 `native/ext`。不改函数签名、枚举值、格式、日志。不出现本游戏的名字和地址。
- 插在上游函数里的行，缺少对应的生成头时，编译结果必须与上游一致。上游有些测试会单独取出函数编译。用原测试核对无扩展的行为，再用带生成头的宿主核对应用行为，不能只验一边。
- 从 PJDIOS 来的没有数量上限，但能用新文件解决就不改原文件。自动生成的 `Tables.*.generated.swift` 不手改。
- 依据：旧工程改了 28 个文件，试合 48 个上游 PR 有 20 个冲突。只插行的原型只有 2 个（原型没编译过）。【实】

## 什么时候接

- **NX2Android**：碰到它已经修好的问题；阶段 1 走一次流程（B10）；阶段 3 开始前。发布前只试合，不接。它发版不回归旧游戏，好不好用只能自己验。
- **PJDIOS**：用户说 iOS 版更新了就跟。

接上游单独提交，不和功能混在一起。

## 跟一次 PJDIOS 更新

1. 看改了什么：`git --no-optional-locks -C <副本> log --stat <上次>..<这次> -- native/modkit native/eden native/apple/devmods/host native/apple/devmods/nvn features profiles`。上次的提交号在 `upstream.json` 的 `commit`。
2. 再看**不会自动过来的**两处：`native/runtime` 的宿主改动，要用的照做法写进 `native/ext`；`pjdios/*.py` 里做底和生成的步骤，要用的补进 Swift。
3. 玩家看得见的新功能，规格里没有的，列给用户挑。
4. `check`，没问题再 `take`。有冲突时，格式和转换听上游，规则、Eden 当普通包和安卓的部分听本仓库。
5. 跑门：`index`、`delta`、`diff`、`py`，加上内核的用例。核对 144 首的身份和固定用例没变。成绩身份变了就停下，问用户。
6. 真机导入一个包，打完一首，退出重开，成绩还在。
7. 提交，在下表加一行。

跟一次 NX2Android 更新，步骤相同，第 2、3 步换成：看我们设的 `DM_*` 开关和用到的函数还在不在、默认值变了没有。合并后先跑 `thin`，再编译、上真机、量内存。

| 日期 | 上游 | 提交 | 接了什么 |
| --- | --- | --- | --- |
| 2026-12-27 | NX2Android | `edb8b502185b` | 【实】首次导入运行层和工具，排除美版配置、iOS、GUI 和打包目录 |
| 2026-12-27 | PJDIOS | `ba4bea40bd6b` | 【实】首次导入内核、功能、配置、Eden 和三个头文件 |

## 用未合的 PR 演练

【实，仅电脑】2026-12-28 两边基线未变。演练用的是[未合的 PR #901](https://github.com/shirai91/nx2android/pull/901)。原头 `837721789ddc` 比 main 落后 55 个提交，直接接会退掉模式锁、局域网菜单和时钟等待优化，还会撞到菜单和观察门的插行。`check` 和 `take` 都拒绝它。

从项目根目录开始。已有裸仓库时省去第一行，只更新它的 main 和所选 PR。以下合并仅在临时克隆里进行。

```powershell
git clone --bare --single-branch --branch main --no-tags https://github.com/shirai91/nx2android private/upstream/nx2android
$nx = (Resolve-Path private/upstream/nx2android).Path
git -C $nx fetch --no-tags origin refs/pull/901/head:refs/pull/901/head
$main = git -C $nx rev-parse main
$pr = git -C $nx rev-parse refs/pull/901/head
git -C $nx rev-list --left-right --count "$main...$pr"
git -C $nx diff --stat "$main...$pr"
git clone --bare --local $nx private/lab/B10/nx-candidate
$trial = (Resolve-Path private/lab/B10/nx-candidate).Path
git -C $trial fetch --no-tags origin refs/pull/901/head:refs/pull/901/head
$tree = git -C $trial merge-tree --write-tree $main $pr
if ($LASTEXITCODE) { throw "上游有冲突，先核对 $tree" }
$id = git -C $trial commit-tree $tree -p $main -p $pr -m "演练 PR 901"
git -C $trial update-ref refs/heads/b10-candidate $id
git clone . private/lab/B10/rehearsal
Set-Location private/lab/B10/rehearsal
python -B tools/upstream.py check nx2android $trial $id
```

1. 【实】两父提交 `2a8731eb99f5` 为本地合成，上游没有这个对象。第一父是 `edb8b502185b`，第二父是 PR 原头。只动 5 个文件，自动合并无冲突。重做时提交号随时间和署名变化。
2. 检查通过后在项目临时克隆里把 `check` 换成 `take`，核对结果后提交在克隆里。设 `local.properties` 的 `pjd.main` 指向原项目根目录。跑 `thin nx2android $trial` 和 `delta`。用 `git ls-tree -r`、`git cat-file --batch` 按映射对比未登记的上游文件。再跑 `index delta diff py doctor native-build android`，上机另跑 `native` 和演奏测试。
3. 用 `git diff --binary --relative=native/runtime/ --output=private/runtime.diff <快照号> -- native/runtime/` 导出补丁，快照号取合并后 `upstream.json` 的 `snapshot`。完整上游同一提交克隆两份，一份原样，一份用 `git apply --index` 打补丁，同级放项目的 `ext/`。设 `PYTHONUTF8=1`，两边跑 `python -B -m unittest discover tests -v`，按名字比失败项。上游会单独取出编码函数，`emit` 和 `site_window` 也得能在没有配方记录器时调用。

【实，仅电脑】PJDIOS 用本机仓库的临时克隆，在已改过的 `game.tsv` 的 `romfs_marker` 之前加一行注释，提交在临时克隆里。再用独立的项目克隆做 `check`、`take`、`thin`，保留了安卓字段和新增注释。

## 前端和菜单的上游对照

【实，仅电脑】基线和候选各准备原样、带插行两份完整上游。四份保留原 `tests/`，逐文件核对测试摘要。在每份根目录用 Windows Python 执行原测试。临时把 `cc.exe` 转发器所在目录放在 `PATH` 最前，`PYTHONPATH` 指向本份根目录和 `tests/`。测试生成的文件放各自的临时目录。下面的环境变量让折叠屏布局和显示比例的设置能随子进程进入 WSL。

```powershell
$env:WSLENV = 'DM_OVERLAY_SPLIT:DM_PRESENT_ASPECT'
python -B -m unittest -v test_overlay_key_release test_overlay_visibility test_fps_counter_options test_menu_scroll test_overlay_layout test_present_display test_touch_stick_response
```

转发器把盘符路径和 `-I` 路径换成 WSL 路径，用 `wsl.exe -d PJDF-24.04 --exec /usr/bin/cc` 编译原 C 文件。`-o` 对应的程序存成 ELF，由同名 Windows 入口在原发行版内执行。参数、标准输出、标准错误和退出码原样转发，不补头、宏或桩。四组按名称比失败和跳过，另记环境差异。JNI 恢复用例用 Windows JDK 头和 GCC 时四组同样编译失败，换 Clang 加 `-fms-extensions` 的结果只作补充。

## 宿主文件系统用例

先在项目克隆跑 `native-build`。在 WSL 的项目根目录执行，`$1` 依次传两份完整上游的根目录。用 WSL 的 ext4 临时目录，Windows 挂载盘上交换目录会报错。适配只供 Linux 测试直接调用 C 函数，不进产品。

```sh
dm="$1/nxnative/dm"
gen=$(dirname private/build/ctest/gen/*/game_profile.h)
cc -D_GNU_SOURCE -O1 -ffunction-sections -Wl,--gc-sections \
  -I"$dm/host" -I"$dm/android/compat/include" -I"$gen" \
  tests/session/upstream_fs_linux.c "$dm/host/tests/t_fs_stub.c" -o private/build/t_fs
TMPDIR=/tmp private/build/t_fs
```

【实，仅电脑】基线两份各 55 项全过。两父提交两份各 57 项全过，目录各读出 5003 条。上游改 `dir_snapshot` 或 `rom_overlay_path` 时也要查 [扩展层](../../native/ext/romfs_dir.h)。插行后走扩展层，Git 不会报同类逻辑的冲突。游戏演奏走镜像，不能证明纯散目录在真机生效。

## 换成方案一

方案一是引用上游，不自带。先保证 `thin` 能过，然后：

1. 在 NX2Android 的分叉里，把 `native/runtime` 的改动提交一次。推送归用户。
2. 把 `native/runtime` 换成指向分叉的子模块，路径不变，别处不用改。
3. 从 `upstream.json` 删掉 `nx2android` 那一段，从 `DELTA.tsv` 删掉对应的行。
4. **完整的上游带着美版配置**，它和日版的 build ID 相同。同一处影片修复会改两遍，改写器会因此停下，还会多出强制 1440p。分叉里要删掉美版那份 `patches.py`。`thin` 查不出这一点。【静】

PJDIOS 的代码不换。

## 归属

| 类别 | 路径 |
| --- | --- |
| 工具和用例 | [upstream.py](../../tools/upstream.py)、[test_upstream.py](../../tests/test_upstream.py)、[Linux 测试适配](../../tests/session/upstream_fs_linux.c) |
| 登记 | [upstream.json](../../upstream.json)、[DELTA.tsv](../../DELTA.tsv)、[THIRD-PARTY.md](../../THIRD-PARTY.md) |
