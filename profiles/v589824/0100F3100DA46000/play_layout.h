// 日版 main 的 23 号门。原指令和事件号见同目录 hooks-android.tsv。
#pragma once

enum {
    PLAY_GATE = 23, PLAY_JUDGE = 1, PLAY_SELECT = 2, PLAY_RESULT = 3,
    PLAY_WAIT = 21, PLAY_COOL = 0,
    WINDOW = 0x13264, KIND = 0x14, REMAINING = 0x18,
    SORT = 0x26198, DIFFICULTY = 0x261a0, EDITION = 0x261a4, RANDOM_ROW = 0x39,
    GRADE = 0, PV = 0x2c, LEVEL = 0x34, EXTRA = 0x38, NOTES = 0x16c,
    COOL = 0x170, FINE = 0x174, SAFE = 0x178, SAD = 0x17c, WORST = 0x180,
    MAX_COMBO = 0x198, SCORE = 0x1a4, ACHIEVEMENT = 0x1a8,
};
