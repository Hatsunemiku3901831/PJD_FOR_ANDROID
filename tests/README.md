# tests

```powershell
python -B tools/gate.py check py
```

- 只用自制数据，不放游戏文件、MOD 包和从它们截出来的片段。
- 规则类的用例，期望结果要独立写出来，不能调用被测代码去算。
- Swift 内核的用例跟着代码放在 `modkit/Tests`，应用的用例放在 `android/`。

归属见[工作区卡](../docs/cards/workspace.md)，接上游的用例见[上游卡](../docs/cards/upstream.md)。
