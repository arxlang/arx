#ifndef IRX_SET_RUNTIME_H
#define IRX_SET_RUNTIME_H

#include "irx_list_runtime.h"

/* Set descriptors own a dense array followed by a private hash index. They
 * share destruction and indexed reads with lists. Inputs are borrowed.
 * Outputs are initialized and may be read only after successful return. */
enum irx_set_operation {
  IRX_SET_COPY = 0,
  IRX_SET_UNION,
  IRX_SET_INTERSECTION,
  IRX_SET_DIFFERENCE,
  IRX_SET_SYMMETRIC_DIFFERENCE,
  IRX_SET_EQUAL,
  IRX_SET_SUBSET,
  IRX_SET_STRICT_SUBSET,
  IRX_SET_DISJOINT
};

int32_t irx_set_add(irx_list* set, const void* key);
int32_t irx_set_discard(irx_list* set, const void* key, int32_t required);
int32_t irx_set_contains(const irx_list* set, const void* key);
int32_t irx_set_pop(irx_list* set, void* out);
int32_t irx_set_from_list(const irx_list* source, irx_list* out,
                          int32_t boolean_keys);
int32_t irx_set_combine(int32_t op, const irx_list* left,
                        const irx_list* right, irx_list* out);
int32_t irx_set_update(int32_t op, irx_list* left, const irx_list* right);
int32_t irx_set_compare(int32_t op, const irx_list* left,
                        const irx_list* right);

#endif
