#include <jni.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "pjd_kit.h"

// pjd_call 同步执行。环境和局部引用只在当前调用栈里使用，回调返回后不再保留。
typedef struct {
    JNIEnv *env;
    jobject hooks;
    jmethodID progress, cancelled;
    jboolean failed;
} Callbacks;

static void report(void *opaque, const char *stage, int64_t done, int64_t total, int64_t written) {
    Callbacks *call = opaque;
    if (call->failed) return;
    JNIEnv *env = call->env;
    // 阶段名是内核固定的中文短语。文件名等任意 UTF-8 都放在字节数组中。
    jstring label = (*env)->NewStringUTF(env, stage);
    if (!label) {
        call->failed = JNI_TRUE;
        return;
    }
    (*env)->CallVoidMethod(env, call->hooks, call->progress, label, (jlong)done, (jlong)total, (jlong)written);
    call->failed = (*env)->ExceptionCheck(env);
    (*env)->DeleteLocalRef(env, label);
}

static int32_t cancelled(void *opaque) {
    Callbacks *call = opaque;
    if (call->failed) return 1;
    JNIEnv *env = call->env;
    jboolean stop = (*env)->CallBooleanMethod(env, call->hooks, call->cancelled);
    call->failed = (*env)->ExceptionCheck(env);
    return stop || call->failed;
}

static jbyteArray no_memory(JNIEnv *env) {
    jclass error = (*env)->FindClass(env, "java/lang/OutOfMemoryError");
    if (error) {
        (*env)->ThrowNew(env, error, "内核请求或应答过大");
        (*env)->DeleteLocalRef(env, error);
    }
    return NULL;
}

static jbyteArray copy_reply(JNIEnv *env, const char *response) {
    size_t length = strlen(response);
    if (length > INT32_MAX) return no_memory(env);
    jbyteArray result = (*env)->NewByteArray(env, (jsize)length);
    if (!result) return NULL;
    (*env)->SetByteArrayRegion(env, result, 0, (jsize)length, (const jbyte *)response);
    return result;
}

JNIEXPORT jbyteArray JNICALL Java_dev_pjdfa_game_work_Kit_call(
        JNIEnv *env, jobject self, jstring operation, jbyteArray request, jobject hooks) {
    (void)self;
    Callbacks call = {.env = env, .hooks = hooks};
    jclass type = (*env)->GetObjectClass(env, hooks);
    if (!type) return NULL;
    call.progress = (*env)->GetMethodID(env, type, "progress", "(Ljava/lang/String;JJJ)V");
    if (call.progress) call.cancelled = (*env)->GetMethodID(env, type, "cancelled", "()Z");
    (*env)->DeleteLocalRef(env, type);
    if (!call.cancelled) return NULL;

    jsize length = (*env)->GetArrayLength(env, request);
    char *json = malloc((size_t)length + 1);
    if (!json) return no_memory(env);
    (*env)->GetByteArrayRegion(env, request, 0, length, (jbyte *)json);
    if ((*env)->ExceptionCheck(env)) {
        free(json);
        return NULL;
    }
    json[length] = 0;
    // C 接口遇 NUL 会提前截断。把含裸 NUL 的请求交给内核按无效 JSON 处理。
    if (memchr(json, 0, (size_t)length)) json[0] = 0;
    const char *name = (*env)->GetStringUTFChars(env, operation, NULL);
    if (!name) {
        free(json);
        return NULL;
    }
    char *response = pjd_call(name, json, report, cancelled, &call);
    (*env)->ReleaseStringUTFChars(env, operation, name);
    free(json);

    // 回调异常保持挂起，请求内核取消，释放应答后由工作线程接住原异常。
    jbyteArray result = call.failed ? NULL : copy_reply(env, response);
    pjd_free(response);
    return result;
}

JNIEXPORT jstring JNICALL Java_dev_pjdfa_game_work_Kit_version(JNIEnv *env, jobject self) {
    (void)self;
    return (*env)->NewStringUTF(env, pjd_kit_version());
}
