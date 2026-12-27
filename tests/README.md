# tests

```powershell
python -B tools/gate.py check py
```

- 只用自制数据，不放游戏文件、MOD 包和从它们截出来的片段。
- 规则类的用例，期望结果要独立写出来，不能调用被测代码去算。
- Swift 内核的用例跟着代码放在 `modkit/Tests`，应用的用例放在 `android/`。自制输入由 [device_cases.py](../pjd/device_cases.py) 生成，100 MB 数据只在本机生成。详见[内核验证](../docs/SETUP.md#安卓内核验证)。

归属见[工作区卡](../docs/cards/workspace.md)，接上游的用例见[上游卡](../docs/cards/upstream.md)。
