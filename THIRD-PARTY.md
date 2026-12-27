# 第三方代码

每加一份第三方代码，在这里加一行。各自的许可文件跟着代码走。

| 来源 | 用在哪里 | 许可 | 状态 |
| --- | --- | --- | --- |
| [NX2Android](https://github.com/shirai91/nx2android) `edb8b502185bb4a67af652296adb93d1d669654f` | `native/runtime` | [MIT](native/runtime/nxnative/LICENSE)，另见[随附组件](native/runtime/nxnative/dm/third_party/README.md)、[libadrenotools](native/runtime/nxnative/dm/third_party/libadrenotools/LICENSE)、[linkernsbypass](native/runtime/nxnative/dm/third_party/libadrenotools/lib/linkernsbypass/LICENSE)、[SGSR](native/runtime/nxnative/dm/android/shaders/sgsr1.LICENSE) | 【实】A1 已导入 |
| [PJDIOS](https://github.com/Hatsunemiku3901831/PJDIOS-C2Research) `ba4bea40bd6b255aa9754108d58f9a48461c6633` | `modkit`、`features`、`profiles`、`native/eden`、`native/devmods` | MIT，© 2026 PJDIOS contributors，全文见下 | 【实】A1 已导入 |
| libarchive、liblzma、stb_vorbis、TOMLDecoder、DSC 参数表 | 随 PJDIOS 导入 `modkit` | [来源、版本和许可](modkit/THIRD-PARTY.md) | 【实】A1 已导入 |

## 只参考、不搬代码

| 项目 | 许可 | 参考什么 |
| --- | --- | --- |
| [DivaModLoader](https://github.com/blueskythlikesclouds/DivaModLoader) | MIT | 配置、查找次序、合表的行为 |
| [DivaModManager](https://github.com/TekkaGB/DivaModManager) 及其分支 | GPL-3.0 | 管理器的使用方式 |
| MikuMikuSwitchPlugin、eden-to-switch | GPL-2.0 | 公开说明里的事实 |
| AutoPlay、ModifierAPI | 专有，禁止反编译和取用部件 | 公开说明里的功能 |
| DivaMixPlus、pjdv_mega39s_android、AutoPlayH | 没有识别到许可证 | 公开说明 |

## PJDIOS 许可原文

```
MIT License

Copyright (c) 2026 PJDIOS contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
