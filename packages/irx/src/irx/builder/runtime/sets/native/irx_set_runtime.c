#include "irx_set_runtime.h"

#include <stddef.h>
#include <stdlib.h>
#include <string.h>

static uint8_t* key_at(const irx_list* set, size_t index) {
  return set->data + index * (size_t)set->element_size;
}

/* Capacity is a power of two and at least eight, so the index starts
 * at an address aligned for size_t. Zero buckets are unused. */
static size_t* buckets(const irx_list* set) {
  return (size_t*)key_at(set, (size_t)set->capacity);
}

static size_t key_hash(const irx_list* set, const void* key) {
  const uint8_t* bytes = key;
  size_t length = (size_t)set->element_size;
  if (set->element_kind == IRX_LIST_STRING_ELEMENT) {
    const char* text;
    memcpy(&text, key, sizeof(text));
    bytes = (const uint8_t*)text;
    length = strlen(text);
  }
  uint64_t hash = UINT64_C(14695981039346656037);
  for (size_t i = 0; i < length; ++i) {
    hash = (hash ^ bytes[i]) * UINT64_C(1099511628211);
  }
  return (size_t)(hash ^ (hash >> 32));
}

static int equal_key(const irx_list* set, const void* a, const void* b) {
  if (set->element_kind == IRX_LIST_STRING_ELEMENT) {
    const char* first;
    const char* second;
    memcpy(&first, a, sizeof(first));
    memcpy(&second, b, sizeof(second));
    return strcmp(first, second) == 0;
  }
  return memcmp(a, b, (size_t)set->element_size) == 0;
}

static size_t find_slot(const irx_list* set, const void* key) {
  size_t mask = (size_t)set->capacity - 1;
  size_t slot = key_hash(set, key) & mask;
  size_t* index = buckets(set);
  while (index[slot] != 0
         && !equal_key(set, key_at(set, index[slot] - 1), key)) {
    slot = (slot + 1) & mask;
  }
  return slot;
}

static int32_t grow(irx_list* set) {
  size_t capacity = (size_t)set->capacity;
  size_t slot_size = (size_t)set->element_size + sizeof(size_t);
  if (capacity > SIZE_MAX / slot_size / 2 || capacity > INT64_MAX / 2) {
    return IRX_LIST_CAPACITY_OVERFLOW;
  }
  capacity = capacity == 0 ? 8 : capacity * 2;
  uint8_t* data = calloc(capacity, slot_size);
  if (data == NULL) {
    return IRX_LIST_ALLOCATION_FAILED;
  }
  if (set->length != 0) {
    memcpy(data, set->data, (size_t)set->length * (size_t)set->element_size);
  }
  free(set->data);
  set->data = data;
  set->capacity = (int64_t)capacity;
  for (size_t i = 0; i < (size_t)set->length; ++i) {
    buckets(set)[find_slot(set, key_at(set, i))] = i + 1;
  }
  return IRX_LIST_OK;
}

int32_t irx_set_contains(const irx_list* set, const void* key) {
  return set->length != 0 && buckets(set)[find_slot(set, key)] != 0;
}

int32_t irx_set_add(irx_list* set, const void* key) {
  size_t slot = 0;
  if (set->capacity != 0) {
    slot = find_slot(set, key);
    if (buckets(set)[slot] != 0) {
      return IRX_LIST_OK;
    }
  }
  if (set->length >= set->capacity / 2) {
    int32_t status = grow(set);
    if (status != IRX_LIST_OK) {
      return status;
    }
    slot = find_slot(set, key);
  }
  uint8_t* destination = key_at(set, (size_t)set->length);
  if (set->element_kind == IRX_LIST_STRING_ELEMENT) {
    const char* text;
    memcpy(&text, key, sizeof(text));
    size_t size = strlen(text) + 1;
    char* copy = malloc(size);
    if (copy == NULL) {
      return IRX_LIST_ALLOCATION_FAILED;
    }
    memcpy(copy, text, size);
    memcpy(destination, &copy, sizeof(copy));
  } else {
    memcpy(destination, key, (size_t)set->element_size);
  }
  ++set->length;
  buckets(set)[slot] = (size_t)set->length;
  return IRX_LIST_OK;
}

/* Relocate the last dense entry into the vacated entry and restore the
 * linear-probe chain without leaving tombstones. If out is nonnull, ownership
 * of the removed key passes to the caller. */
static void erase(irx_list* set, size_t slot, void* out) {
  size_t* index = buckets(set);
  size_t removed = index[slot] - 1;
  size_t last = (size_t)set->length - 1;
  uint8_t* value = key_at(set, removed);
  if (out != NULL) {
    memcpy(out, value, (size_t)set->element_size);
  } else if (set->element_kind == IRX_LIST_STRING_ELEMENT) {
    char* text;
    memcpy(&text, value, sizeof(text));
    free(text);
  }
  if (last != removed) {
    uint8_t* last_key = key_at(set, last);
    /* Clear the removed bucket before moving its possibly freed string. */
    index[slot] = 0;
    size_t mask = (size_t)set->capacity - 1;
    size_t probe = key_hash(set, last_key) & mask;
    while (index[probe] != last + 1) {
      probe = (probe + 1) & mask;
    }
    index[probe] = removed + 1;
    memcpy(value, last_key, (size_t)set->element_size);
  }
  index[slot] = 0;
  --set->length;
  size_t mask = (size_t)set->capacity - 1;
  for (size_t next = (slot + 1) & mask; index[next]; next = (next + 1) & mask) {
    size_t entry = index[next];
    index[next] = 0;
    index[find_slot(set, key_at(set, entry - 1))] = entry;
  }
}

int32_t irx_set_discard(irx_list* set, const void* key, int32_t required) {
  if (set->length) {
    size_t slot = find_slot(set, key);
    if (buckets(set)[slot]) {
      erase(set, slot, NULL);
      return IRX_LIST_OK;
    }
  }
  return required ? IRX_LIST_OUT_OF_RANGE : IRX_LIST_OK;
}

int32_t irx_set_pop(irx_list* set, void* out) {
  memset(out, 0, (size_t)set->element_size);
  if (!set->length) {
    return IRX_LIST_OUT_OF_RANGE;
  }
  erase(set, find_slot(set, key_at(set, (size_t)set->length - 1)), out);
  return IRX_LIST_OK;
}

static int32_t collect(const irx_list* source, const irx_list* filter,
                       int keep_present, irx_list* out) {
  for (size_t i = 0; i < (size_t)source->length; ++i) {
    const void* key = key_at(source, i);
    if (filter == NULL || irx_set_contains(filter, key) == keep_present) {
      int32_t status = irx_set_add(out, key);
      if (status != IRX_LIST_OK) {
        return status;
      }
    }
  }
  return IRX_LIST_OK;
}

int32_t irx_set_from_list(const irx_list* source, irx_list* out,
                          int32_t boolean_keys) {
  if (!boolean_keys) {
    return irx_set_combine(IRX_SET_COPY, source, NULL, out);
  }
  irx_list result = {NULL, 0, 0, 1, IRX_LIST_TRIVIAL_ELEMENT};
  for (size_t i = 0; i < (size_t)source->length; ++i) {
    uint8_t bit = *key_at(source, i) & 1;
    int32_t status = irx_set_add(&result, &bit);
    if (status != IRX_LIST_OK) {
      irx_list_destroy(&result);
      return status;
    }
  }
  *out = result;
  return IRX_LIST_OK;
}

int32_t irx_set_combine(int32_t op, const irx_list* left,
                        const irx_list* right, irx_list* out) {
  irx_list result = {NULL, 0, 0, left->element_size, left->element_kind};
  int32_t status;
  switch (op) {
    case IRX_SET_COPY:
    case IRX_SET_UNION:
      status = collect(left, NULL, 0, &result);
      break;
    case IRX_SET_INTERSECTION:
      if (right->length < left->length) {
        const irx_list* smaller = right;
        right = left;
        left = smaller;
      }
      status = collect(left, right, 1, &result);
      break;
    case IRX_SET_DIFFERENCE:
    case IRX_SET_SYMMETRIC_DIFFERENCE:
      status = collect(left, right, 0, &result);
      break;
    default:
      return IRX_LIST_INVALID_ARGUMENT;
  }
  if (status == IRX_LIST_OK
      && (op == IRX_SET_UNION || op == IRX_SET_SYMMETRIC_DIFFERENCE)) {
    status = collect(right, left, 0, &result);
  }
  if (status == IRX_LIST_OK) {
    *out = result;
  } else {
    irx_list_destroy(&result);
  }
  return status;
}

int32_t irx_set_update(int32_t op, irx_list* left, const irx_list* right) {
  if (left == right) {
    if (op == IRX_SET_DIFFERENCE || op == IRX_SET_SYMMETRIC_DIFFERENCE) {
      irx_list_destroy(left);
    }
    return IRX_LIST_OK;
  }
  if (op == IRX_SET_INTERSECTION || op == IRX_SET_DIFFERENCE) {
    int keep_present = op == IRX_SET_INTERSECTION;
    size_t i = 0;
    while (i < (size_t)left->length) {
      const void* key = key_at(left, i);
      if (irx_set_contains(right, key) == keep_present) {
        ++i;
      } else {
        erase(left, find_slot(left, key), NULL);
      }
    }
    return IRX_LIST_OK;
  }
  if (right->length == 0) {
    return IRX_LIST_OK;
  }
  irx_list result = {0};
  int32_t status = irx_set_combine(op, left, right, &result);
  if (status == IRX_LIST_OK) {
    irx_list_destroy(left);
    *left = result;
  }
  return status;
}

int32_t irx_set_compare(int32_t op, const irx_list* left,
                        const irx_list* right) {
  if (op == IRX_SET_DISJOINT) {
    if (right->length < left->length) {
      const irx_list* smaller = right;
      right = left;
      left = smaller;
    }
  } else if (left->length > right->length
             || (op == IRX_SET_EQUAL && left->length != right->length)
             || (op == IRX_SET_STRICT_SUBSET && left->length == right->length)) {
    return 0;
  }
  for (size_t i = 0; i < (size_t)left->length; ++i) {
    if (irx_set_contains(right, key_at(left, i)) == (op == IRX_SET_DISJOINT)) {
      return 0;
    }
  }
  return 1;
}
