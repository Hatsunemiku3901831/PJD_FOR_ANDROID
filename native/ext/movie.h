#include "../runtime/nxnative/dm/host/hle.h"
#include <string.h>

// Let the SDK inspect the file first, then match its extractor to a WebM source.
HLE_FORCE("_ZNK5movie11NnExtractor13GetFileFormatEPNS_9MediaDataE",
          "use the SDK's detected WebM container type", int, ext_movie_format, char *self, void *data) {
    int (*format)(char *, void *) = guest_sym("_ZNK5movie11NnExtractor13GetFileFormatEPNS_9MediaDataE");
    unsigned char (*find)(const void *, const char *, const char **) = guest_sym("_ZNK5movie9MediaData10FindStringEPKcPS2_");
    const char *mime;
    int result = format(self, data);
    if (!result && (find(data, "mime", &mime) & 1) && !strcmp(mime, "video/webm"))
        *(int *)(self + 0x20) = 3;
    return result;
}
