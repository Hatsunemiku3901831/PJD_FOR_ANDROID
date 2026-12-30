// 手机外放的低延迟输出。上游的输出单元原样包含在末尾，这里只接管它开流、启动、停止和关闭四步。
// 有的系统不给应用低延迟输出，媒体声音还要多过一段很长的处理。应用给出外放的设备号 EXT_SPEAKER_ID 时，把外放换到通话输出：单声道，自己控制预存多少。
// 耳机、蓝牙和拿得到低延迟输出的手机不受影响。
#include <aaudio/AAudio.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <unistd.h>

enum { BLOCK = 240, KEEP = 1440 };

__attribute__((weak)) void ext_voice_volume(int on) { (void)on; }   // 音量键跟着换

static struct {
    AAudioStream *stream;
    AAudioStream_dataCallback render;
    AAudioStream_errorCallback fail;
    void *user;
    pthread_t thread;
    _Atomic int running, leave;
} voice;   // 通话输出同时只能开一条
static __thread AAudioStream_dataCallback asked_render;
static __thread AAudioStream_errorCallback asked_fail;
static __thread void *asked_context;

// 接上了耳机一类的新设备。通话输出指定了外放，系统不会自动切走，要重新选路。
void ext_output_added(void) { atomic_store(&voice.leave, 1); }

static void fill_silence(AAudioStream *stream) {
    static const int16_t zero[BLOCK];
    while (AAudioStream_write(stream, zero, BLOCK, 0) == BLOCK) {}
}

static void write_voice(AAudioStream *stream) {
    int16_t stereo[BLOCK * 2], mono[BLOCK];
    fill_silence(stream);   // 缓冲满了系统才开始放
    int keep = KEEP, sounding = 0, gaps = AAudioStream_getXRunCount(stream), most = AAudioStream_getBufferSizeInFrames(stream);
    while (atomic_load(&voice.running)) {
        if (atomic_load(&voice.leave)) { voice.fail(stream, voice.user, AAUDIO_ERROR_DISCONNECTED); return; }
        int now = AAudioStream_getXRunCount(stream);
        if (now != gaps) {
            gaps = now;
            if (sounding && keep + BLOCK <= most) keep += BLOCK;   // 静音时断了听不见，后台常有，不多留
            if (sounding) fprintf(stderr, "[dm] audio: voice output underrun %d, keeping %d frames\n", now, keep);
            fill_silence(stream);
        }
        while (AAudioStream_getFramesWritten(stream) - AAudioStream_getFramesRead(stream) + BLOCK <= keep) {
            int next = voice.render(stream, voice.user, stereo, BLOCK);
            sounding = 0;
            for (int i = 0; i < BLOCK; i++) sounding |= mono[i] = (int16_t)((stereo[2 * i] + stereo[2 * i + 1]) / 2);
            int written = AAudioStream_write(stream, mono, BLOCK, 20000000);
            if (written < 0) { voice.fail(stream, voice.user, written); return; }
            if (next == AAUDIO_CALLBACK_RESULT_STOP) { AAudioStream_requestStop(stream); return; }
        }
        usleep(1000);
    }
}

// 开流和停流在运行层自建的栈上执行，不能从那里调用 Java，音量键只在这个线程切换。
static void *voice_writer(void *stream) {
    pthread_setname_np(pthread_self(), "voice output");
    setpriority(PRIO_PROCESS, 0, -16);
    ext_voice_volume(1);
    write_voice(stream);
    ext_voice_volume(0);
    return NULL;
}

static void set_render(AAudioStreamBuilder *builder, AAudioStream_dataCallback render, void *user) {
    asked_render = render;
    asked_context = user;
    AAudioStreamBuilder_setDataCallback(builder, render, user);
}

static void set_fail(AAudioStreamBuilder *builder, AAudioStream_errorCallback fail, void *user) {
    asked_fail = fail;
    AAudioStreamBuilder_setErrorCallback(builder, fail, user);
}

static int wants_voice(AAudioStream *stream) {
    const char *speaker = getenv("EXT_SPEAKER_ID");
    return speaker && AAudioStream_getDeviceId(stream) == atoi(speaker) && !voice.stream &&
           AAudioStream_getPerformanceMode(stream) != AAUDIO_PERFORMANCE_MODE_LOW_LATENCY &&
           AAudioStream_getFormat(stream) == AAUDIO_FORMAT_PCM_I16 && AAudioStream_getChannelCount(stream) == 2;
}

static aaudio_result_t open_stream(AAudioStreamBuilder *builder, AAudioStream **out) {
    aaudio_result_t result = AAudioStreamBuilder_openStream(builder, out);
    if (result != AAUDIO_OK) return result;
    if (!wants_voice(*out)) return result;
    AAudioStream *direct;
    AAudioStreamBuilder_setUsage(builder, AAUDIO_USAGE_VOICE_COMMUNICATION);
    AAudioStreamBuilder_setContentType(builder, AAUDIO_CONTENT_TYPE_SPEECH);
    AAudioStreamBuilder_setDeviceId(builder, AAudioStream_getDeviceId(*out));   // 不指定会送到听筒
    AAudioStreamBuilder_setChannelCount(builder, 1);
    AAudioStreamBuilder_setDataCallback(builder, NULL, NULL);
    if (AAudioStreamBuilder_openStream(builder, &direct) != AAUDIO_OK) return result;
    AAudioStream_close(*out);
    voice.stream = *out = direct;
    voice.render = asked_render;
    voice.fail = asked_fail;
    voice.user = asked_context;
    atomic_store(&voice.leave, 0);
    fprintf(stderr, "[dm] audio: voice output on the speaker, buffer %d, keeping %d frames\n", AAudioStream_getBufferSizeInFrames(direct), KEEP);
    return result;
}

static aaudio_result_t start(AAudioStream *stream) {
    aaudio_result_t result = AAudioStream_requestStart(stream);
    if (result == AAUDIO_OK && stream == voice.stream) {
        atomic_store(&voice.running, 1);
        pthread_create(&voice.thread, NULL, voice_writer, stream);
    }
    return result;
}

static void end_writer(AAudioStream *stream) {
    if (stream == voice.stream && atomic_exchange(&voice.running, 0)) pthread_join(voice.thread, NULL);
}

static aaudio_result_t stop(AAudioStream *stream) {
    end_writer(stream);
    return AAudioStream_requestStop(stream);
}

static aaudio_result_t close_output(AAudioStream *stream) {
    end_writer(stream);
    if (stream == voice.stream) voice.stream = NULL;
    return AAudioStream_close(stream);
}

#define AAudioStreamBuilder_setDataCallback set_render
#define AAudioStreamBuilder_setErrorCallback set_fail
#define AAudioStreamBuilder_openStream open_stream
#define AAudioStream_requestStart start
#define AAudioStream_requestStop stop
#define AAudioStream_close close_output
#include "audiotoolbox_aaudio.c"
