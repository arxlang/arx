```
title: Compiled tests for stdlib.toml
```

import toml from stdlib
import TomlValue from stdlib.toml


fn test_toml_tables_and_round_trip() -> none:
  source: str = (
    "title = 'Arx'\r\nnetwork.\"a.b\".enabled = true\r\n" +
    "[owner.address]\nstreet = 'Main'\n" +
    "[owner]\nname = \"Ana\"\n" +
    "[[services]]\nname = 'edge'\n[services.config]\nport = 80\n" +
    "[[services]]\nname = 'worker'\nconfig.port = 9000\n" +
    "flags = [1, # mixed types and a trailing comma\n  'x', true,]\n"
  )
  config: TomlValue = toml.loads(source)
  assert config.kind() == "table"
  assert config.size() == 4
  assert config.key_at(0).as_str() == "title"
  assert config.get<str>("title") == "Arx"
  assert config.get("network").get("a.b").get<bool>("enabled")
  assert config.get("owner").get("address").get<str>("street") == "Main"
  assert config.get("owner").get<str>("name") == "Ana"

  services: TomlValue = config.get<TomlValue>("services")
  assert services.kind() == "array"
  assert services.size() == 2
  assert services.at(0).get("config").get<i64>("port") == 80
  assert services.at(1).get("config").get<i64>("port") == 9000
  flags: TomlValue = services.at(1).get("flags")
  assert flags.at(0).as_i64() == 1
  assert flags.at(1).as_str() == "x"
  assert flags.at(2).as_bool()
  copy: TomlValue = toml.loads(toml.dumps(config))
  assert toml.dumps(copy) == toml.dumps(config)
  assert copy.get("services").at(1).get<str>("name") == "worker"
  assert toml.loads("# empty\n").size() == 0


fn test_toml_scalars() -> none:
  source: str = (
    "decimal = -9_000\nhex = 0x7f\nbin = 0b1010\noct = 0o17\n" +
    "ratio = +1_2.5e-1\npositive = inf\nnegative = -inf\nnan = +nan\n" +
    "date = 2024-02-29\ntime = 07:32:00.123456789\n" +
    "local = 2024-02-29 07:32:00\n" +
    "offset = 2024-02-29T07:32:00.0123-05:30\n"
  )
  values: TomlValue = toml.loads(source)
  assert values.get<i64>("decimal") == -9000
  assert values.get<i64>("hex") == 127
  assert values.get<i64>("bin") == 10
  assert values.get<i64>("oct") == 15
  assert values.get<f64>("ratio") == 1.25
  assert values.get<f64>("positive") > 1e308
  assert values.get<f64>("negative") < -1e308
  try:
    cast(values.get<f64>("nan"), i64)
    assert false, "NaN converted to an integer"
  except ValueError:
    assert values.get("nan").kind() == "float"
  assert values.get("date").kind() == "local_date"
  assert values.get("date").as_datetime_text() == "2024-02-29"
  assert values.get("time").kind() == "local_time"
  assert values.get("time").as_datetime_text() == "07:32:00.123456789"
  assert values.get("local").kind() == "local_datetime"
  assert values.get("local").as_datetime_text() == "2024-02-29T07:32:00"
  assert values.get("offset").kind() == "offset_datetime"
  assert values.get("offset").as_datetime_text() == (
    "2024-02-29T07:32:00.0123-05:30"
  )


fn test_toml_strings() -> none:
  source: str = (
    "label = \"é\\U0001f600\\u007f\"\n" +
    "literal = 'C:\\path\\new#entry'\n" +
    "paragraph = \"\"\"\r\none \\\r\n  two\r\nlast\"\"\"\r\n" +
    "raw = '''\r\nfirst\r\nsecond'''\r\n" +
    "\"\\U00000000\" = \"escaped key\"\n" +
    "nul = \"\\u0000\"\n"
  )
  value: TomlValue = toml.loads(source)
  assert value.get<str>("label") == "é😀" + chr(127)
  assert value.get<str>("literal") == "C:\\path\\new#entry"
  assert value.get<str>("paragraph") == "one two\nlast"
  assert value.get<str>("raw") == "first\nsecond"
  assert value.key_at(4).encoded() == "\"\\u0000\""
  assert value.get("nul").encoded() == "\"\\u0000\""
  assert toml.dumps(toml.loads(toml.dumps(value))) == toml.dumps(value)
  try:
    value.get<str>("nul")
    assert false, "decoded NUL accepted as an Arx string"
  except ValueError as error:
    assert error.message == "NUL cannot be represented as Arx text"


fn test_toml_diagnostics() -> none:
  try:
    toml.loads("a = 1\r\n\"\\u0061\" = 2")
    assert false, "duplicate decoded key accepted"
  except ValueError as error:
    assert error.message == "TOML line 2, column 1: duplicate key"

  invalid: list[str] = [
    "x = 01", "x = 0_1", "x = 1__2", "x = +0x01", "x = 1e", "x = 1.",
    "x = 2023-02-29", "x = 12:10:00Z", "x = 2000-01-01T12:59:12+24:00",
    "x = \"\\uD800\"", "x = \"\\x20\"", "x = \"open", "x = [1,,2]",
    "x = {a = 1,}", "x = {a = 1}\nx.b = 2", "x.a = 1\n[x]\n",
    "x = []\n[[x]]\n", "[x]\n[x]\n", "\r", "x = 1 # comment\ry = 2",
  ]
  for source in invalid:
    try:
      toml.loads(source)
      assert false, "invalid TOML accepted"
    except ValueError:
      assert true

  value: TomlValue = toml.loads("number = '8080'\nlarge = 9223372036854775808")
  try:
    value.get<i64>("number")
    assert false, "string coerced to a number"
  except TypeError:
    assert value.get<str>("number") == "8080"
  try:
    value.get<i64>("large")
    assert false, "integer overflow accepted"
  except OverflowError:
    assert value.get("large").kind() == "integer"
  try:
    value.get<bool>("missing")
    assert false, "missing key accepted"
  except KeyError:
    assert true
  try:
    toml.dumps(value.get("number"))
    assert false, "scalar emitted as a document"
  except TypeError:
    assert true
