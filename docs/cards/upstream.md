# 接新的上游（upstream）

**范围** 怎样接 NX2Android 和 PJDIOS 的新版本，怎样换成方案一。

**现状** 【实】A1 已导入两个上游，起点见下表。B10 再接一次 NX2Android 更新。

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
| `python -B tools/upstream.py check <名> <副本> <提交>` | 试合一遍，报冲突的文件。不改仓库 |
| `python -B tools/upstream.py take <名> <副本> <提交>` | 真的合并，停在提交以前。工作树必须干净，没跟踪的文件也算 |
| `python -B tools/upstream.py thin <名> <副本>` | 我们的改动能不能打到完整的上游上。不编译 |
| `python -B tools/upstream.py delta` | 改过的文件登记了没有，超没超限。`delta` 门就是它 |

注意：
- `check` 和 `take` 都必须写提交号，不写就只打印用法。查 PJDIOS 的新版，先用 `git --no-optional-locks -C C:\AI\PJDIOS rev-parse HEAD` 取它现在的提交。
- `take` 以后用普通的 `git commit` 提交。不许压成一个提交，也不许变基，不然下次认不出上次的快照。浅克隆也不行。
- NX2Android 的本机目录只读，不能在里面 `git fetch`。要新版本时，另外克隆一份裸仓库到 `private/upstream/`，在那里更新。

## 改动的规矩

- 改过的每个文件，在 [DELTA.tsv](../../DELTA.tsv) 登记一行：路径、类型、卡号、原因、能不能提给上游。
- **新加的文件也要登记**，只要放在上表的目录里。例如 `features/autoplay`、`profiles` 里的安卓配置、`modkit` 里的安卓实现。
- `native/runtime` 有上限：改动的文件不超过 16 个，加不超过 200 行，删不超过 30 行。新文件的名字以 `ext_` 开头，不计入这三项。
- 只插行，一处一两句调用，逻辑放 `native/ext`。不改函数签名、枚举值、格式、日志。不出现本游戏的名字和地址。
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
| 工具和用例 | [upstream.py](../../tools/upstream.py)、[test_upstream.py](../../tests/test_upstream.py) |
| 登记 | [upstream.json](../../upstream.json)、[DELTA.tsv](../../DELTA.tsv)、[THIRD-PARTY.md](../../THIRD-PARTY.md) |
