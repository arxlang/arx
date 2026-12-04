#include "irx_class_runtime.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
  uint64_t references;
  uint64_t weak_references;
  void* payload;
  int32_t completed;
  int32_t collection_loans;
  irx_class_drop drop;
} irx_class_owner;

static int32_t irx_class_error(char* error, const char* message) {
  if (error) snprintf(error, IRX_CLASS_ERROR_CAPACITY, "%s", message);
  return 1;
}
static irx_class_owner* irx_class_token(void* value) {
  irx_class_owner* owner;
  memcpy(&owner, value, sizeof(owner));
  return owner;
}
/* Keep operations on a token within the library that allocated it. */
static int32_t irx_class_retain_owner(irx_class_owner* owner, char* error) {
  if (!owner->references || owner->references == UINT64_MAX)
    return irx_class_error(error, "invalid class retain or resurrection");
  owner->references++;
  return 0;
}
static int32_t irx_class_retain_weak_owner(irx_class_owner* owner, char* error) {
  if (owner->weak_references == UINT64_MAX)
    return irx_class_error(error, "class weak reference count overflow");
  owner->weak_references++;
  return 0;
}
static void irx_class_release_weak_owner(irx_class_owner* owner) {
  if (!--owner->weak_references) free(owner);
}
int32_t irx_class_create(size_t size, irx_class_drop drop, void** out,
                         char* error) {
  irx_class_owner* owner;
  void* value;
  if (error) error[0] = 0;
  if (out) *out = NULL;
  if (!out || !drop || size < sizeof(owner))
    return irx_class_error(error, "invalid class creation contract");
  owner = calloc(1, sizeof(*owner));
  if (!owner) return irx_class_error(error, "class allocation failed");
  value = calloc(1, size);
  if (!value) {
    free(owner);
    return irx_class_error(error, "class payload allocation failed");
  }
  owner->references = 1;
  owner->weak_references = 1;
  owner->payload = value;
  owner->drop = drop;
  memcpy(value, &owner, sizeof(owner));
  *out = value;
  return 0;
}
int32_t irx_class_retain(void* value, char* error) {
  if (error) error[0] = 0;
  return value ? irx_class_retain_owner(irx_class_token(value), error) : 0;
}
int32_t irx_class_release(void* context, void* value, char* error) {
  irx_class_owner* owner;
  int32_t status;
  if (error) error[0] = 0;
  if (!value) return 0;
  owner = irx_class_token(value);
  if (!owner->references)
    return irx_class_error(error, "class release during destruction");
  if (--owner->references) return 0;
  owner->payload = NULL;
  status = owner->drop(context, value, error);
  free(value);
  irx_class_release_weak_owner(owner);
  return status;
}
int32_t irx_class_weak_retain(void* token, char* error) {
  if (error) error[0] = 0;
  return token ? irx_class_retain_weak_owner(token, error) : 0;
}
void irx_class_weak_release(void* token) {
  if (token) irx_class_release_weak_owner(token);
}
int32_t irx_class_downgrade(void* value, void** out, char* error) {
  irx_class_owner* owner;
  int32_t status;
  if (error) error[0] = 0;
  if (!out) return irx_class_error(error, "missing class downgrade output");
  *out = NULL;
  if (!value) return 0;
  owner = irx_class_token(value);
  status = irx_class_retain_weak_owner(owner, error);
  if (!status) *out = owner;
  return status;
}
int32_t irx_class_upgrade(void* token, void** out, char* error) {
  irx_class_owner* owner = token;
  int32_t status;
  if (error) error[0] = 0;
  if (!out) return irx_class_error(error, "missing class upgrade output");
  *out = NULL;
  if (!owner || !owner->payload) return 0;
  status = irx_class_retain_owner(owner, error);
  if (!status) *out = owner->payload;
  return status;
}
int32_t irx_class_require(void* value, char* error) {
  if (error) error[0] = 0;
  return value ? 0 : irx_class_error(error, "access to an empty class value");
}
int32_t irx_class_borrow_collection(void* value, int32_t exclusive) {
  if (!value || (exclusive != 0 && exclusive != 1)) return 1;
  int32_t* loans = &irx_class_token(value)->collection_loans;
  if (exclusive) {
    if (*loans != 0) return 1;
    *loans = -1;
  } else {
    if (*loans < 0 || *loans == INT32_MAX) return 1;
    ++*loans;
  }
  return 0;
}

void irx_class_end_collection_borrow(void* value) {
  if (!value) return;
  int32_t* loans = &irx_class_token(value)->collection_loans;
  if (*loans < 0) *loans = 0;
  else if (*loans > 0) --*loans;
}

void irx_class_complete(void* value) { irx_class_token(value)->completed++; }
int32_t irx_class_completed(void* value) {
  return irx_class_token(value)->completed;
}
void irx_class_record(int32_t status, const char* error, int32_t* first,
                      char* first_error) {
  if (!status || *first) return;
  *first = status;
  if (first_error) snprintf(first_error, IRX_CLASS_ERROR_CAPACITY, "%s", error);
}
