#include "../../native/ext/movie.h"
#include <assert.h>
#include <string.h>

static int result, found;
static const char *detected;
static int original(char *self, void *data) { (void)self; (void)data; return result; }
static unsigned char find_string(const void *data, const char *key, const char **out) {
    (void)data; assert(!strcmp(key, "mime")); *out = detected; return found;
}
void *guest_sym(const char *name) {
    if (strstr(name, "GetFileFormat")) return (void *)original;
    assert(strstr(name, "FindString")); return (void *)find_string;
}
int main(void) {
    union { long long align; char bytes[64]; } extractor = {0};
    int *type = (int *)(extractor.bytes + 0x20);
    *type = 1; detected = "video/webm"; found = 1; result = 0;
    assert(ext_movie_format(extractor.bytes, 0) == 0 && *type == 3);
    *type = 1; detected = "video/mp4";
    assert(ext_movie_format(extractor.bytes, 0) == 0 && *type == 1);
    detected = "video/webm"; found = 0;
    assert(ext_movie_format(extractor.bytes, 0) == 0 && *type == 1);
    found = 1; result = 7;
    assert(ext_movie_format(extractor.bytes, 0) == 7 && *type == 1);
    return 0;
}
