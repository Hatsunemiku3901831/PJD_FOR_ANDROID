#ifndef PJD_KIT_H
#define PJD_KIT_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* 所有字符串都是以 NUL 结尾的 UTF-8。stage 只在本次回调内有效。
 * 回调和 context 可传 NULL，取消回调返回非零表示取消。 */
typedef void (*pjd_progress_fn)(void *context, const char *stage,
                                int64_t done, int64_t total, int64_t written);
typedef int32_t (*pjd_cancelled_fn)(void *context);

/* 同步调用，回调只在调用线程执行，返回后不再使用 context。
 * 在回调中再次调用会得到 busy。返回值由调用方用 pjd_free 释放一次。 */
char *pjd_call(const char *operation, const char *json, pjd_progress_fn progress,
               pjd_cancelled_fn cancelled, void *context);
void pjd_free(char *response);

/* 内核源码的 SHA-256。返回值属于库，不能释放。 */
const char *pjd_kit_version(void);

#ifdef __cplusplus
}
#endif

#endif
