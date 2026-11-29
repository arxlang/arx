#ifndef IRX_LIST_RUNTIME_H
#define IRX_LIST_RUNTIME_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct irx_list {
  uint8_t* data;
  int64_t length;
  int64_t capacity;
  int64_t element_size;
  /* One irx_list_element_kind value. */
  int32_t element_kind;
} irx_list;

typedef enum irx_list_element_kind {
  IRX_LIST_TRIVIAL_ELEMENT = 0,
  IRX_LIST_STRING_ELEMENT = 1,
  IRX_LIST_LIST_ELEMENT = 2
} irx_list_element_kind;

typedef enum irx_list_status {
  IRX_LIST_OK = 0,
  IRX_LIST_INVALID_ARGUMENT = 1,
  IRX_LIST_CAPACITY_OVERFLOW = 2,
  IRX_LIST_ALLOCATION_FAILED = 3,
  IRX_LIST_OUT_OF_RANGE = 4
} irx_list_status;

/* Borrows value; strings and child lists are copied. Failure never publishes
   an item. Destroy drops every initialized owner before the backing storage. */
int32_t irx_list_append(irx_list* list, const void* value);
/* Borrows source and initializes a distinct, empty output descriptor.
   Success publishes independently owned storage. Failure leaves both
   descriptors unchanged and releases all partially copied elements. */
int32_t irx_list_clone(const irx_list* source, irx_list* out);
/* Output remains NULL on failure; callers may dereference only on success. */
int32_t irx_list_at(const irx_list* list, int64_t index, void** out);
/* Borrowed sequence callback: size is the exact scalar byte width (1..8).
 * Success publishes zero-extended raw bits and validity 1; failure clears both.
 * No element conversion, ownership transfer, or mutation is performed. */
int32_t irx_list_sequence_read(const void* source, int64_t index, int32_t size,
                              uint64_t* bits, int32_t* valid);
void irx_list_destroy(irx_list* list);
const char* irx_list_status_message(int32_t status);

#ifdef __cplusplus
}
#endif

#endif
