#include "irx_list_runtime.h"

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define IRX_LIST_MIN_CAPACITY 4

static int32_t irx_list_next_capacity(
    int64_t current_capacity,
    int64_t* out_capacity) {
  if (out_capacity == NULL || current_capacity < 0) {
    return IRX_LIST_INVALID_ARGUMENT;
  }
  if (current_capacity < IRX_LIST_MIN_CAPACITY) {
    *out_capacity = IRX_LIST_MIN_CAPACITY;
    return IRX_LIST_OK;
  }
  if (current_capacity > INT64_MAX / 2) {
    return IRX_LIST_CAPACITY_OVERFLOW;
  }
  *out_capacity = current_capacity * 2;
  return IRX_LIST_OK;
}

static int irx_list_valid_owned_element(const irx_list* list) {
  switch (list->element_kind) {
    case IRX_LIST_STRING_ELEMENT:
      return list->element_size == (int64_t)sizeof(char*);
    case IRX_LIST_LIST_ELEMENT:
      return list->element_size == (int64_t)sizeof(irx_list);
    default: return 0;
  }
}

static int32_t irx_list_validate(const irx_list* list) {
  if (!list || list->element_size <= 0 || list->length < 0 ||
      list->capacity < 0 ||
      list->length > list->capacity || (list->capacity && !list->data) ||
      (list->element_kind != IRX_LIST_TRIVIAL_ELEMENT &&
       !irx_list_valid_owned_element(list))) {
    return IRX_LIST_INVALID_ARGUMENT;
  }
  if ((uint64_t)list->capacity >
      (uint64_t)SIZE_MAX / (uint64_t)list->element_size) {
    return IRX_LIST_CAPACITY_OVERFLOW;
  }
  return IRX_LIST_OK;
}

static int32_t irx_list_grow(irx_list* list) {
  int64_t new_capacity = 0;
  int32_t status = irx_list_next_capacity(list->capacity, &new_capacity);
  if (status != IRX_LIST_OK) return status;
  if ((uint64_t)new_capacity >
      (uint64_t)SIZE_MAX / (uint64_t)list->element_size) {
    return IRX_LIST_CAPACITY_OVERFLOW;
  }
  size_t new_size = (size_t)new_capacity * (size_t)list->element_size;
  void* new_data = realloc(list->data, new_size);
  if (new_data == NULL) return IRX_LIST_ALLOCATION_FAILED;
  list->data = (uint8_t*)new_data;
  list->capacity = new_capacity;
  return IRX_LIST_OK;
}

int32_t irx_list_append(irx_list* list, const void* value) {
  if (!value) return IRX_LIST_INVALID_ARGUMENT;
  int32_t status = irx_list_validate(list);
  if (status != IRX_LIST_OK) return status;
  char* owned_string = NULL;
  irx_list owned_list;
  if (list->element_kind != IRX_LIST_TRIVIAL_ELEMENT) {
    if (list->element_kind == IRX_LIST_STRING_ELEMENT) {
      const char* source = NULL;
      memcpy(&source, value, sizeof(source));
      if (!source) return IRX_LIST_INVALID_ARGUMENT;
      size_t length = strlen(source);
      if (length == SIZE_MAX) return IRX_LIST_CAPACITY_OVERFLOW;
      owned_string = (char*)malloc(length + 1);
      if (!owned_string) return IRX_LIST_ALLOCATION_FAILED;
      memcpy(owned_string, source, length + 1);
      value = &owned_string;
    } else {
      owned_list = (irx_list){0};
      status = irx_list_clone((const irx_list*)value, &owned_list);
      if (status != IRX_LIST_OK) return status;
      value = &owned_list;
    }
  }

  if (list->length >= list->capacity) {
    status = irx_list_grow(list);
    if (status != IRX_LIST_OK) {
      free(owned_string);
      if (list->element_kind == IRX_LIST_LIST_ELEMENT)
        irx_list_destroy(&owned_list);
      return status;
    }
  }

  memcpy(
      list->data + ((size_t)list->length * (size_t)list->element_size),
      value,
      (size_t)list->element_size);
  list->length += 1;
  return IRX_LIST_OK;
}

int32_t irx_list_clone(const irx_list* source, irx_list* out) {
  if (!out || out == source || out->data || out->length || out->capacity)
    return IRX_LIST_INVALID_ARGUMENT;
  int32_t status = irx_list_validate(source);
  if (status != IRX_LIST_OK) return status;

  irx_list result = {NULL, 0, 0, source->element_size, source->element_kind};
  if (source->length != 0) {
    size_t bytes = (size_t)source->length * (size_t)source->element_size;
    result.data = (uint8_t*)malloc(bytes);
    if (!result.data) return IRX_LIST_ALLOCATION_FAILED;
    result.capacity = source->length;
    if (source->element_kind != IRX_LIST_TRIVIAL_ELEMENT) {
      for (int64_t i = 0; i < source->length; ++i) {
        status = irx_list_append(
            &result, source->data + (size_t)i * (size_t)source->element_size);
        if (status != IRX_LIST_OK) {
          irx_list_destroy(&result);
          return status;
        }
      }
    } else {
      memcpy(result.data, source->data, bytes);
      result.length = source->length;
    }
  }
  *out = result;
  return IRX_LIST_OK;
}

int32_t irx_list_at(const irx_list* list, int64_t index, void** out) {
  if (out) *out = NULL;
  if (!list || !out || list->length < 0 || list->capacity < list->length ||
      list->element_size <= 0 ||
      (list->element_kind != IRX_LIST_TRIVIAL_ELEMENT &&
       !irx_list_valid_owned_element(list)))
    return IRX_LIST_INVALID_ARGUMENT;
  if (index < 0 || index >= list->length) return IRX_LIST_OUT_OF_RANGE;
  if (!list->data) return IRX_LIST_INVALID_ARGUMENT;
  if ((uint64_t)index > SIZE_MAX / (uint64_t)list->element_size)
    return IRX_LIST_CAPACITY_OVERFLOW;
  *out = list->data + ((size_t)index * (size_t)list->element_size);
  return IRX_LIST_OK;
}

int32_t irx_list_sequence_read(const void* source, int64_t index, int32_t size,
                               uint64_t* bits, int32_t* valid) {
  if (bits) *bits = 0;
  if (valid) *valid = 0;
  const irx_list* list = (const irx_list*)source;
  if (!list || !bits || !valid || size < 1 || size > 8 ||
      list->element_size != size ||
      list->element_kind != IRX_LIST_TRIVIAL_ELEMENT)
    return 1;
  void* item = NULL;
  int32_t status = irx_list_at(list, index, &item);
  if (status) return status;
  /* Load at the native width before extending; preserve big-endian hosts. */
  switch (size) {
    case 1: {
      uint8_t v;
      memcpy(&v, item, 1);
      *bits = v;
      break;
    }
    case 2: {
      uint16_t v;
      memcpy(&v, item, 2);
      *bits = v;
      break;
    }
    case 4: {
      uint32_t v;
      memcpy(&v, item, 4);
      *bits = v;
      break;
    }
    case 8:
      memcpy(bits, item, 8);
      break;
    default:
      return 1;
  }
  *valid = 1;
  return 0;
}

void irx_list_destroy(irx_list* list) {
  if (list == NULL) {
    return;
  }
  if (list->element_kind == IRX_LIST_STRING_ELEMENT && list->data) {
    for (int64_t index = 0; index < list->length; ++index) {
      char* value = NULL;
      memcpy(&value, list->data + (size_t)index * sizeof(value), sizeof(value));
      free(value);
    }
  } else if (list->element_kind == IRX_LIST_LIST_ELEMENT && list->data) {
    for (int64_t index = 0; index < list->length; ++index) {
      irx_list* child = (irx_list*)(list->data + (size_t)index * sizeof(*child));
      irx_list_destroy(child);
    }
  }
  free(list->data);
  list->data = NULL;
  list->length = 0;
  list->capacity = 0;
}

const char* irx_list_status_message(int32_t status) {
  switch (status) {
    case IRX_LIST_OK: return "";
    case IRX_LIST_INVALID_ARGUMENT:
      return "dynamic list operation received an invalid argument";
    case IRX_LIST_CAPACITY_OVERFLOW: return "dynamic list capacity overflow";
    case IRX_LIST_ALLOCATION_FAILED: return "dynamic list allocation failed";
    case IRX_LIST_OUT_OF_RANGE: return "dynamic list index out of range";
    default: return "dynamic list operation returned an unknown status";
  }
}

/* Only callable lists enter this path. Nested descriptors own independent
 * buffers through the normal list ABI; each copied leaf also owns a receiver. */
static int irx_callable_list_valid(const irx_list* list) {
  if (irx_list_validate(list) != IRX_LIST_OK) return 0;
  if (list->element_kind == IRX_LIST_TRIVIAL_ELEMENT)
    return list->element_size == (int64_t)(3 * sizeof(void*));
  if (list->element_kind != IRX_LIST_LIST_ELEMENT) return 0;
  const irx_list* children = (const irx_list*)list->data;
  for (int64_t i = 0; i < list->length; ++i)
    if (!irx_callable_list_valid(&children[i])) return 0;
  return 1;
}

static int32_t irx_list_receiver_refs(const irx_list* list, int64_t count,
                                      void* context, char* error,
                                      irx_list_retain retain,
                                      irx_list_release release) {
  int32_t first = 0;
  char later[IRX_LIST_ERROR_CAPACITY];
  for (int64_t i = 0; i < count; ++i) {
    const void* item = list->data + (size_t)i * (size_t)list->element_size;
    char* message = first ? later : error;
    int32_t status;
    if (list->element_kind == IRX_LIST_LIST_ELEMENT) {
      const irx_list* child = (const irx_list*)item;
      status = irx_list_receiver_refs(child, child->length, context, message,
                                      retain, release);
    } else {
      void* receiver;
      memcpy(&receiver, (const uint8_t*)item + sizeof(void*), sizeof(receiver));
      status = retain ? retain(receiver, message)
                      : release(context, receiver, message);
    }
    if (status && retain) {
      irx_list_receiver_refs(list, i, context, later, NULL, release);
      return status;
    }
    if (status && !first) first = status;
  }
  return first;
}

static int32_t irx_list_error(char* error, int32_t status) {
  if (error) snprintf(error, IRX_LIST_ERROR_CAPACITY, "%s", irx_list_status_message(status));
  return status;
}

int32_t irx_list_callable_append(irx_list* list, const void* value,
                                 void* context, char* error,
                                 irx_list_retain retain, irx_list_release release) {
  if (!value || !retain || !release || irx_list_validate(list) != IRX_LIST_OK)
    return irx_list_error(error, IRX_LIST_INVALID_ARGUMENT);
  void* leaf[3];
  if (list->element_kind == IRX_LIST_TRIVIAL_ELEMENT) {
    if (list->element_size != sizeof(leaf)) return irx_list_error(error, IRX_LIST_INVALID_ARGUMENT);
    memcpy(leaf, value, sizeof(leaf));
    value = leaf;
  } else if (list->element_kind != IRX_LIST_LIST_ELEMENT ||
             !irx_callable_list_valid((const irx_list*)value)) {
    return irx_list_error(error, IRX_LIST_INVALID_ARGUMENT);
  }
  irx_list one = {(uint8_t*)value, 1, 1, list->element_size, list->element_kind};
  int32_t status = irx_list_receiver_refs(&one, 1, context, error, retain, release);
  if (status) return status;
  status = irx_list_append(list, value);
  if (status) {
    irx_list_receiver_refs(&one, 1, context, error, NULL, release);
    return irx_list_error(error, status);
  }
  return status;
}

int32_t irx_list_callable_clone(const irx_list* source, irx_list* out,
                                void* context, char* error,
                                irx_list_retain retain, irx_list_release release) {
  if (!retain || !release || !irx_callable_list_valid(source))
    return irx_list_error(error, IRX_LIST_INVALID_ARGUMENT);
  if (!out || out == source || out->data || out->length || out->capacity)
    return irx_list_error(error, IRX_LIST_INVALID_ARGUMENT);
  irx_list copy = {0};
  int32_t status = irx_list_clone(source, &copy);
  if (status) return irx_list_error(error, status);
  status = irx_list_receiver_refs(&copy, copy.length, context, error, retain, release);
  if (status) irx_list_destroy(&copy);
  else *out = copy;
  return status;
}

int32_t irx_list_callable_destroy(irx_list* list, void* context, char* error,
                                  irx_list_release release) {
  if (!list || !release) return irx_list_error(error, IRX_LIST_INVALID_ARGUMENT);
  if (!list->data && !list->length && !list->capacity) return IRX_LIST_OK;
  if (!irx_callable_list_valid(list)) return irx_list_error(error, IRX_LIST_INVALID_ARGUMENT);
  /* Detach before running user finalizers, which may reenter the caller. */
  irx_list owned = *list;
  list->data = NULL;
  list->length = list->capacity = 0;
  int32_t status = irx_list_receiver_refs(&owned, owned.length, context, error, NULL, release);
  irx_list_destroy(&owned);
  return status;
}
