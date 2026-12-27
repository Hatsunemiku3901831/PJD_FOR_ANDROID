# native

| 目录 | 来源 | 怎么改 |
| --- | --- | --- |
| `runtime/` | NX2Android，A1 导入 | 只插行，登记 [DELTA.tsv](../DELTA.tsv)。不出现本游戏的名字和地址 |
| `ext/` | 自己写 | 通用扩展：新的观察门、读镜像、菜单入口。不认识本游戏 |
| `session/` | 自己写 | 唯一认识本游戏的宿主代码，提供 `pjd_host.h`，启动时接上各功能 |
| `eden/` | PJDIOS，A1 导入 | 成绩和歌词的会话。能不改就不改，登记 DELTA |
| `devmods/` | PJDIOS，A1 导入 | 三个头文件，读内核写的歌单、衣装名、补字表。同上 |

依赖只有一个方向：`session` → `ext` → `runtime`。`features/` 里的 C 代码只包含 `pjd_host.h`，不包含运行层的头文件。

MOD 内核不在这里，在 `modkit/`。

表的格式看[交给游戏的表](../docs/formats/tables.md)。细节看[运行层卡](../docs/cards/host.md)、[成绩卡](../docs/cards/scores.md)，接新版本看[上游卡](../docs/cards/upstream.md)。
