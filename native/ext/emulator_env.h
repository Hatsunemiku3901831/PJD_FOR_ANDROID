#pragma once

// 在启动游戏线程之前确定。计时和脏页追踪直接读这个标志，信号处理期间不查系统属性。
int ext_emulator_active;

// 翻译执行时，arm64 的 libc 可能看不到 Java 设置的环境。先同步应用写入的值。
static void ext_emulator_env(JNIEnv *env) {
    char qemu[PROP_VALUE_MAX];
    if (__system_property_get("ro.kernel.qemu", qemu) != 1 || *qemu != '1') return;

    ext_emulator_active = 1;
    jclass os = (*env)->FindClass(env, "android/system/Os");
    jmethodID environ = (*env)->GetStaticMethodID(env, os, "environ", "()[Ljava/lang/String;");
    jobjectArray rows = (*env)->CallStaticObjectMethod(env, os, environ);
    if (!rows) return;
    jsize count = (*env)->GetArrayLength(env, rows);
    for (jsize i = 0; i < count; i++) {
        jstring row = (*env)->GetObjectArrayElement(env, rows, i);
        const char *s = (*env)->GetStringUTFChars(env, row, NULL);
        if (!s) return;
        const char *eq = strchr(s, '=');
        if (eq && (!strncmp(s, "DM_", 3) || !strncmp(s, "EXT_APP_", 8) || !strncmp(s, "PJD_", 4))) {
            char *name = strndup(s, eq - s);
            setenv(name, eq + 1, 1);
            free(name);
        }
        (*env)->ReleaseStringUTFChars(env, row, s);
        (*env)->DeleteLocalRef(env, row);
    }

    // 模拟器使用复制池，回读范围不明时运行层仍会做完整合并。
    setenv("DM_VK_POOL_READBACK_RANGES", "1", 1);
    setenv("DM_VK_NO_ZEROCOPY", "1", 1);
    setenv("DM_VK_X_FENCES", "1", 1);
    setenv("DM_VK_OCCLUSION", "0", 1);
}
