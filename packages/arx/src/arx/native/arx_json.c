/* JSON values keep byte spans in one immutable document. A child retains
 * that document independently of the parent Arx object. */
#if defined(__APPLE__)
#define _DARWIN_C_SOURCE
#elif !defined(_WIN32) && !defined(_GNU_SOURCE)
#define _GNU_SOURCE
#endif

#include <locale.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#ifdef __APPLE__
#include <xlocale.h>
#endif

enum json_status {
  JSON_OK, JSON_INVALID, JSON_DEPTH, JSON_ALLOC, JSON_OVERFLOW
};

enum json_kind {
  JSON_NULL, JSON_FALSE, JSON_TRUE, JSON_NUMBER, JSON_STRING,
  JSON_ARRAY, JSON_OBJECT
};

enum { JSON_MAX_DEPTH = 256 };

struct json_token {
  enum json_kind kind;
  size_t start, end, next, count;
  /* Escaped strings alone need decoded storage. count is their byte length
   * (or their raw UTF-8 length when decoded is NULL). */
  union {
    char* decoded;
    size_t members_offset;
  } data;
};

typedef struct arx_json_document {
  size_t refs, size, capacity;
  char* text;
  struct json_token* tokens;
  size_t* members;
} arx_json_document;

struct json_parser {
  arx_json_document* document;
  const char* cursor;
  enum json_status status;
  size_t member_count;
};

arx_json_document* arx_json_new(void) {
  arx_json_document* document = calloc(1, sizeof(*document));
  if (document) document->refs = 1;
  return document;
}

arx_json_document* arx_json_retain(arx_json_document* document) {
  ++document->refs;
  return document;
}

void arx_json_release(arx_json_document* document) {
  if (!document || --document->refs) return;
  for (size_t i = 0; i < document->size; ++i)
    if (document->tokens[i].kind == JSON_STRING)
      free(document->tokens[i].data.decoded);
  free(document->members);
  free(document->tokens);
  free(document->text);
  free(document);
}

static void skip_whitespace(struct json_parser* parser) {
  while (*parser->cursor == ' ' || *parser->cursor == '\t' ||
         *parser->cursor == '\n' || *parser->cursor == '\r')
    ++parser->cursor;
}

static bool consume(struct json_parser* parser, char expected) {
  if (*parser->cursor != expected) return false;
  ++parser->cursor;
  return true;
}

static bool is_digit(char ch) {
  return ch >= '0' && ch <= '9';
}

static bool take_digits(struct json_parser* parser) {
  const char* start = parser->cursor;
  while (is_digit(*parser->cursor)) ++parser->cursor;
  return parser->cursor != start;
}

static bool take_number(struct json_parser* parser) {
  consume(parser, '-');
  if (!consume(parser, '0') && !take_digits(parser)) return false;
  if (consume(parser, '.') && !take_digits(parser)) return false;
  if (consume(parser, 'e') || consume(parser, 'E')) {
    if (!consume(parser, '+')) consume(parser, '-');
    return take_digits(parser);
  }
  return true;
}

static bool take_literal(struct json_parser* parser, const char* literal) {
  size_t length = strlen(literal);
  if (strncmp(parser->cursor, literal, length) != 0) return false;
  parser->cursor += length;
  return true;
}

static bool read_hex4(const char** cursor, uint32_t* value) {
  *value = 0;
  for (int i = 0; i < 4; ++i) {
    const unsigned char ch = (unsigned char)**cursor;
    uint32_t digit;
    if (ch >= '0' && ch <= '9') digit = ch - '0';
    else if (ch >= 'a' && ch <= 'f') digit = ch - 'a' + 10;
    else if (ch >= 'A' && ch <= 'F') digit = ch - 'A' + 10;
    else return false;
    *value = (*value << 4) | digit;
    ++*cursor;
  }
  return true;
}

static bool read_escape(const char** cursor, uint32_t* value) {
  char ch = **cursor;
  if (ch == 0) return false;
  ++*cursor;
  switch (ch) {
    case '"': case '\\': case '/': *value = (uint32_t)ch; return true;
    case 'b': *value = '\b'; return true;
    case 'f': *value = '\f'; return true;
    case 'n': *value = '\n'; return true;
    case 'r': *value = '\r'; return true;
    case 't': *value = '\t'; return true;
    case 'u': break;
    default: return false;
  }
  if (!read_hex4(cursor, value)) return false;
  if (*value < 0xd800 || *value > 0xdfff) return true;
  if (*value > 0xdbff || (*cursor)[0] != '\\' || (*cursor)[1] != 'u')
    return false;
  *cursor += 2;
  uint32_t low;
  if (!read_hex4(cursor, &low) || low < 0xdc00 || low > 0xdfff)
    return false;
  *value = 0x10000 + ((*value - 0xd800) << 10) + (low - 0xdc00);
  return true;
}

static size_t emit_utf8(char* out, uint32_t value) {
  if (value <= 0x7f) {
    out[0] = (char)value;
    return 1;
  }
  size_t width = value <= 0x7ff ? 2 : (value <= 0xffff ? 3 : 4);
  for (size_t i = width - 1; i > 0; --i) {
    out[i] = (char)(0x80 | (value & 0x3f));
    value >>= 6;
  }
  out[0] = (char)((0xf0 << (4 - width)) | value);
  return width;
}

static size_t utf8_width(const char* text) {
  const unsigned char* bytes = (const unsigned char*)text;
  if (bytes[0] < 0x80) return 1;
  size_t width;
  if (bytes[0] >= 0xc2 && bytes[0] <= 0xdf) width = 2;
  else if (bytes[0] >= 0xe0 && bytes[0] <= 0xef) width = 3;
  else if (bytes[0] >= 0xf0 && bytes[0] <= 0xf4) width = 4;
  else return 0;
  for (size_t i = 1; i < width; ++i)
    if (bytes[i] < 0x80 || bytes[i] > 0xbf) return 0;
  if ((bytes[0] == 0xe0 && bytes[1] < 0xa0) ||
      (bytes[0] == 0xed && bytes[1] > 0x9f) ||
      (bytes[0] == 0xf0 && bytes[1] < 0x90) ||
      (bytes[0] == 0xf4 && bytes[1] > 0x8f))
    return 0;
  return width;
}

static bool take_string(struct json_parser* parser, struct json_token* token) {
  const char* start = ++parser->cursor;
  const char* end = start;
  bool escaped = false;
  while (*end != '"') {
    if ((unsigned char)*end < 0x20) return false;
    if (*end == '\\') {
      ++end;
      uint32_t value;
      if (!read_escape(&end, &value)) return false;
      escaped = true;
    } else {
      size_t width = utf8_width(end);
      if (!width) return false;
      end += width;
    }
  }
  parser->cursor = end + 1;
  token->count = (size_t)(end - start);
  if (!escaped) return true;
  token->data.decoded = malloc(token->count + 1);
  if (!token->data.decoded) {
    parser->status = JSON_ALLOC;
    return false;
  }
  char* result = token->data.decoded;
  while (start < end) {
    if (*start == '\\') {
      ++start;
      uint32_t value = 0;
      (void)read_escape(&start, &value);  /* Validated above. */
      result += emit_utf8(result, value);
    } else {
      *result++ = *start++;
    }
  }
  *result = 0;
  token->count = (size_t)(result - token->data.decoded);
  return true;
}

static bool push_token(struct json_parser* parser, size_t* index) {
  arx_json_document* document = parser->document;
  if (document->size == document->capacity) {
    const size_t max_capacity = SIZE_MAX / sizeof(*document->tokens);
    const size_t old = document->capacity;
    size_t capacity = old == 0 ? 32 : (old > max_capacity / 2
                                      ? max_capacity : old * 2);
    if (capacity <= old || capacity > max_capacity) {
      parser->status = JSON_ALLOC;
      return false;
    }
    struct json_token* tokens = realloc(document->tokens,
                                        capacity * sizeof(*tokens));
    if (!tokens) {
      parser->status = JSON_ALLOC;
      return false;
    }
    document->tokens = tokens;
    document->capacity = capacity;
  }
  *index = document->size++;
  document->tokens[*index] = (struct json_token){0};
  return true;
}

static bool take_value(struct json_parser* parser, unsigned depth);

static bool take_container(struct json_parser* parser, unsigned depth,
                           bool object, size_t* count) {
  if (depth == JSON_MAX_DEPTH) {
    parser->status = JSON_DEPTH;
    return false;
  }
  char closing = object ? '}' : ']';
  ++parser->cursor;
  skip_whitespace(parser);
  if (consume(parser, closing)) return true;
  for (;;) {
    if (object) {
      if (*parser->cursor != '"' || !take_value(parser, depth + 1))
        return false;
      skip_whitespace(parser);
      if (!consume(parser, ':')) return false;
    }
    if (!take_value(parser, depth + 1)) return false;
    ++*count;
    skip_whitespace(parser);
    if (consume(parser, closing)) return true;
    if (!consume(parser, ',')) return false;
    skip_whitespace(parser);
  }
}

static bool take_value(struct json_parser* parser, unsigned depth) {
  skip_whitespace(parser);
  size_t index;
  if (!push_token(parser, &index)) return false;
  struct json_token token = {0};
  token.start = (size_t)(parser->cursor - parser->document->text);
  bool valid;
  switch (*parser->cursor) {
    case 'n': token.kind = JSON_NULL; valid = take_literal(parser, "null"); break;
    case 'f': token.kind = JSON_FALSE; valid = take_literal(parser, "false"); break;
    case 't': token.kind = JSON_TRUE; valid = take_literal(parser, "true"); break;
    case '"': token.kind = JSON_STRING; valid = take_string(parser, &token); break;
    case '[': token.kind = JSON_ARRAY;
      valid = take_container(parser, depth, false, &token.count); break;
    case '{': token.kind = JSON_OBJECT;
      valid = take_container(parser, depth, true, &token.count); break;
    default: token.kind = JSON_NUMBER; valid = take_number(parser); break;
  }
  token.end = (size_t)(parser->cursor - parser->document->text);
  token.next = parser->document->size;
  parser->document->tokens[index] = token;
  if (valid && (token.kind == JSON_ARRAY || token.kind == JSON_OBJECT))
    parser->member_count += token.count;
  return valid;
}

/* Each array item or object member owns a token, so the total number of
 * indexed members never exceeds the number of tokens already allocated. */
static bool index_members(arx_json_document* document, size_t count) {
  if (!count) return true;
  document->members = malloc(count * sizeof(*document->members));
  if (!document->members) return false;
  size_t offset = 0;
  for (size_t i = 0; i < document->size; ++i) {
    struct json_token* token = &document->tokens[i];
    if (token->kind != JSON_ARRAY && token->kind != JSON_OBJECT) continue;
    token->data.members_offset = offset;
    for (size_t child = i + 1; child < token->next;) {
      document->members[offset++] = child;
      if (token->kind == JSON_OBJECT) child = document->tokens[child].next;
      child = document->tokens[child].next;
    }
  }
  return true;
}

/* Load exactly once into an unpublished document. Even on failure the owner
 * releases all partial tokens. No reader runs before this call succeeds. */
int32_t arx_json_parse(arx_json_document* document, const char* text) {
  if (!document) return JSON_ALLOC;
  size_t length = strlen(text);
  document->text = malloc(length + 1);
  if (!document->text) return JSON_ALLOC;
  memcpy(document->text, text, length + 1);
  struct json_parser parser = {document, document->text, JSON_INVALID, 0};
  if (!take_value(&parser, 0)) return parser.status;
  skip_whitespace(&parser);
  if (*parser.cursor != 0) return JSON_INVALID;
  return index_members(document, parser.member_count) ? JSON_OK : JSON_ALLOC;
}

int32_t arx_json_kind(const arx_json_document* document, int64_t index) {
  return document->tokens[index].kind;
}

int64_t arx_json_size(const arx_json_document* document, int64_t index) {
  return (int64_t)document->tokens[index].count;
}

int64_t arx_json_at(const arx_json_document* document, int64_t index,
                    int64_t pos, bool key) {
  const struct json_token* token = &document->tokens[index];
  if (pos < 0 || (uint64_t)pos >= token->count) return -1;
  size_t child = document->members[token->data.members_offset + (size_t)pos];
  if (token->kind == JSON_OBJECT && !key) child = document->tokens[child].next;
  return (int64_t)child;
}

static const char* string_data(const arx_json_document* document,
                               const struct json_token* token) {
  return token->data.decoded ? token->data.decoded
                             : document->text + token->start + 1;
}

int64_t arx_json_get(const arx_json_document* document, int64_t index,
                     const char* key) {
  size_t length = strlen(key);
  const struct json_token* object = &document->tokens[index];
  for (size_t i = object->count; i > 0; --i) {
    size_t child = document->members[object->data.members_offset + i - 1];
    const struct json_token* name = &document->tokens[child];
    if (name->count == length &&
        memcmp(string_data(document, name), key, length) == 0)
      return (int64_t)name->next;
  }
  return -1;
}

/* Grammar validation has already bounded the number lexeme. The following
 * byte is a JSON delimiter or NUL. Use a private C locale so a process's
 * decimal separator cannot affect conversion. */
double arx_json_f64(const arx_json_document* document, int64_t index) {
  const char* text = document->text + document->tokens[index].start;
#ifdef _WIN32
  _locale_t locale = _create_locale(LC_NUMERIC, "C");
  if (!locale) return NAN;
  double value = _strtod_l(text, NULL, locale);
  _free_locale(locale);
#else
  locale_t locale = newlocale(LC_NUMERIC_MASK, "C", (locale_t)0);
  if (!locale) return NAN;
  double value = strtod_l(text, NULL, locale);
  freelocale(locale);
#endif
  return value;
}

int32_t arx_json_f64_status(double value) {
  if (isnan(value)) return JSON_ALLOC;
  return isinf(value) ? JSON_OVERFLOW : JSON_OK;
}

/* Owned strings use the malloc ABI. A NULL result means allocation failed;
 * callers check it before reading any text. */
int32_t arx_json_text_status(const char* text) {
  return text ? JSON_OK : JSON_ALLOC;
}

static char* copy_text(const char* text, size_t length) {
  char* result = malloc(length + 1);
  if (result) {
    memcpy(result, text, length);
    result[length] = 0;
  }
  return result;
}

char* arx_json_encoded(const arx_json_document* document, int64_t index) {
  const struct json_token* token = &document->tokens[index];
  return copy_text(document->text + token->start, token->end - token->start);
}

bool arx_json_string_has_nul(const arx_json_document* document, int64_t index) {
  const struct json_token* token = &document->tokens[index];
  return token->data.decoded &&
         memchr(token->data.decoded, 0, token->count) != NULL;
}

char* arx_json_string(const arx_json_document* document, int64_t index) {
  const struct json_token* token = &document->tokens[index];
  return copy_text(string_data(document, token), token->count);
}

char* arx_json_quote(const char* text) {
  size_t length = 2;
  for (const unsigned char* ch = (const unsigned char*)text; *ch; ++ch) {
    size_t width = *ch < 0x20 ? 6 : (*ch == '"' || *ch == '\\' ? 2 : 1);
    if (length > SIZE_MAX - width - 1) return NULL;
    length += width;
  }
  char* result = malloc(length + 1);
  if (!result) return NULL;
  const char* hex = "0123456789abcdef";
  char* out = result;
  *out++ = '"';
  for (const unsigned char* ch = (const unsigned char*)text; *ch; ++ch) {
    if (*ch < 0x20) {
      memcpy(out, "\\u00", 4);
      out += 4;
      *out++ = hex[*ch >> 4];
      *out++ = hex[*ch & 15];
    } else {
      if (*ch == '"' || *ch == '\\') *out++ = '\\';
      *out++ = (char)*ch;
    }
  }
  *out++ = '"';
  *out = 0;
  return result;
}
