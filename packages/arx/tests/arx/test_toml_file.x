```
title: Compiled TOML text file test
```

import toml from stdlib
import TomlValue from stdlib.toml


fn test_toml_open_files() -> none:
  value: TomlValue = toml.loads("[server]\nport = 8080\n")
  with open("toml-test-output.toml", "w") as output:
    toml.dump(value, output)
    output.write("# stream stays open\n")
  with open("toml-test-output.toml") as input:
    assert toml.load(input).get("server").get<i64>("port") == 8080
    assert input.read() == ""
