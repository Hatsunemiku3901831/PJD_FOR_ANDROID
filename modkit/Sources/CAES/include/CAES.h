#pragma once
#include <stdint.h>
#include <stddef.h>

void pjdfa_aes_ecb(int decrypt, const uint8_t key[16], uint8_t *data, size_t size);
void pjdfa_aes_ctr(const uint8_t key[16], const uint8_t upper[8], uint64_t offset,
                   void *data, size_t size);
