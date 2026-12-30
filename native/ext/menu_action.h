#pragma once

// 和音频、外屏菜单使用同一个输入线程和 JNI 调用入口。
static void menu_java(jmethodID method, const char *name);
static void menu_close(void);
static jmethodID ext_manager_method, ext_voice_method, ext_music_method;

JNIEXPORT void JNICALL Java_dev_pjdfa_game_GameActivity_registerManager(JNIEnv *env, jobject activity) {
    jclass type = (*env)->GetObjectClass(env, activity);
    ext_manager_method = (*env)->GetMethodID(env, type, "openManager", "()V");
    ext_voice_method = (*env)->GetMethodID(env, type, "useVoiceVolume", "()V");
    ext_music_method = (*env)->GetMethodID(env, type, "useMusicVolume", "()V");
}

void ext_output_added(void);
JNIEXPORT void JNICALL Java_dev_pjdfa_game_GameActivity_outputAdded(JNIEnv *env, jobject activity) {
    (void)env; (void)activity;
    ext_output_added();
}

// 音频输出切换时调用。
void ext_voice_volume(int on) { menu_java(on ? ext_voice_method : ext_music_method, "音量键"); }

const char *dm_menu_extra_label(void) { return "MOD 管理"; }

void dm_menu_extra_action(void) {
    // 先接上后台暂停，再关菜单，切换期间不会短暂恢复演奏。
    go_background();
    menu_close();
    menu_java(ext_manager_method, "MOD 管理");
}
