```
title: Compiled tests for stdlib.yaml
```

import yaml from stdlib
import YamlValue from stdlib.yaml


fn test_yaml_configuration() -> none:
  source: str = (
    "---\r\nserver:\r\n  port: 8080\r\n  ready: true\r\n  mode: on\r\n"
  )
  assert yaml.loads(source).get("server").get<i64>("port") == 8080
  server: YamlValue = yaml.loads(source).get<YamlValue>("server")
  assert server.get<bool>("ready")
  assert server.get<str>("mode") == "on"
  assert server.get<f64>("port") == 8080.0


fn test_yaml_collections_and_round_trip() -> none:
  source: str = (
    "servers:\n- name: 'café ''#1'''\n  ports: [0x50, 0o121, .5, 1e2,]\n" +
    "- {name: \"\\U0001F600\", ports: [], enabled: False}\n" +
    "rest: {url: https://example.org/#tag, empty:, text: \"null\"}\n...\n"
  )
  value: YamlValue = yaml.loads(source)
  same: YamlValue = yaml.loads(yaml.dumps(value))
  assert same.kind() == "mapping"
  assert same.key_at(0).as_str() == "servers"
  assert same.size() == 2
  servers: YamlValue = same.get("servers")
  assert servers.size() == 2
  assert servers.at(0).get("name").as_str() == "café '#1'"
  assert servers.at(1).get("name").as_str() == "😀"
  assert not servers.at(1).get("enabled").as_bool()
  ports: YamlValue = servers.at(0).get("ports")
  assert ports.at(0).as_i64() == 80
  assert ports.at(1).as_f64() == 81.0
  assert ports.at(2).as_f64() == 0.5
  assert ports.at(3).as_f64() == 100.0
  assert same.get("rest").get("url").as_str() == "https://example.org/#tag"
  assert same.get("rest").get("empty").kind() == "null"
  assert same.get("rest").get("text").as_str() == "null"
  assert yaml.loads("# empty\n").kind() == "null"
  assert yaml.loads("[\n  1, # line comment\n  2\n]").size() == 2


fn test_yaml_block_scalars() -> none:
  # YAML Test Suite A6F9 and K858 cover final breaks and empty content.
  source: str = "strip: |-\n  text\nclip: |\n  text\nkeep: |+\n  text\n\n"
  value: YamlValue = yaml.loads(source)
  assert value.get("strip").as_str() == "text"
  assert value.get("clip").as_str() == "text\n"
  assert value.get("keep").as_str() == "text\n\n"
  empty: YamlValue = yaml.loads("strip: >-\n\nclip: >\n\nkeep: |+\n\n")
  assert empty.get("strip").as_str() == ""
  assert empty.get("clip").as_str() == ""
  assert empty.get("keep").as_str() == "\n"

  # YAML Test Suite 6VJK preserves breaks around more-indented lines.
  folded: YamlValue = yaml.loads(">2-\n  a\n  b\n\n    c\n\n  d\n")
  assert folded.as_str() == "a b\n\n  c\n\nd"
  assert yaml.loads(yaml.dumps(folded)).as_str() == folded.as_str()
  assert yaml.loads("x: |\r\n  ü\r\n  # text\r\n").get("x").as_str() == (
    "ü\n# text\n"
  )


fn test_yaml_diagnostics() -> none:
  try:
    yaml.loads("café: 1\r\n'café': 2\r\n")
    assert false, "duplicate mapping key accepted"
  except ValueError as error:
    assert error.message == "YAML line 2, column 1: duplicate mapping key"

  invalid: list[str] = [
    "x:\n\t- bad", "x: [1 2", "{x: 1, x: 2}", "{? [a]: b}",
    "[&a 1, *a]", "x: !str word", "true: key", "x: .inf", "%YAML 1.2",
    "1\n---\n2", "x: \"\\uD800\"", "x: \"\\0\"", "x: |0\n  bad",
    "x:\n  a: 1\n b: 2", "x: \"unterminated", "a: \"\nb\"",
    # YAML Test Suite 9C9N, CVW2 and N782.
    "flow: [a,\nb,\nc]\n", "[a, b, c,#invalid\n]", "[\n--- ,\n...\n]",
  ]
  for source in invalid:
    try:
      yaml.loads(source)
      assert false, "invalid or unsupported YAML accepted"
    except ValueError:
      assert true

  deep: str = "[]"
  for i in range(128):
    deep = "[" + deep + "]"
  try:
    yaml.loads(deep)
    assert false, "excessive nesting accepted"
  except ValueError:
    assert true


fn test_yaml_access_errors() -> none:
  value: YamlValue = yaml.loads("[9223372036854775808, 'a', 1e400]")
  assert yaml.dumps(value) == "[9223372036854775808, \"a\", 1e400]"
  try:
    value.at(0).as_i64()
    assert false, "integer overflow accepted"
  except OverflowError:
    assert true
  try:
    value.at(2).as_f64()
    assert false, "float overflow accepted"
  except OverflowError:
    assert true
  try:
    value.at(1).as_bool()
    assert false, "wrong type accepted"
  except TypeError:
    assert true
  try:
    value.at(3)
    assert false, "invalid index accepted"
  except IndexError:
    assert true
  try:
    yaml.loads("{}").get<i64>("missing")
    assert false, "missing key accepted"
  except KeyError:
    assert true
  fields: YamlValue = yaml.loads("port: '8080'\nlarge: 9223372036854775808")
  try:
    fields.get<i64>("port")
    assert false, "numeric string converted implicitly"
  except TypeError:
    assert fields.get<str>("port") == "8080"
  try:
    fields.get<i64>("large")
    assert false, "integer overflow accepted"
  except OverflowError:
    assert fields.get("large").kind() == "integer"
