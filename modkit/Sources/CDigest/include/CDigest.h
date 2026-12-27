#pragma once

#include <stddef.h>
#include <stdint.h>

typedef struct pjdfa_hash pjdfa_hash;
pjdfa_hash *pjdfa_hash_create(void);
void pjdfa_hash_update(pjdfa_hash *hash, const uint8_t *bytes, size_t count);
void pjdfa_hash_finish(pjdfa_hash *hash, uint8_t digest[32]);
void pjdfa_hash_destroy(pjdfa_hash *hash);
