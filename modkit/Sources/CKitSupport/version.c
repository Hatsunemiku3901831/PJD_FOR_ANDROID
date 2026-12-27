#include "CKitSupport.h"
#include <stddef.h>

#define TEXT_INNER(value) #value
#define TEXT(value) TEXT_INNER(value)

const char *pjdfa_build_id(void) {
#ifdef PJD_KIT_VERSION
    static const char version[] = TEXT(PJD_KIT_VERSION);
    _Static_assert(sizeof(version) == 65, "PJD_KIT_VERSION must be a SHA-256 digest");
    return version;
#else
    /* 单独构建命令行和测试时没有发布库的版本值。 */
    return NULL;
#endif
}
