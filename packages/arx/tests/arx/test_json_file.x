```
title: Compiled JSON file test
summary: Exercise JSON on the POSIX text file runtime.
```

import json from stdlib
import JsonValue from stdlib.json

fn test_json_files() -> none:
  ```
  title: Read and write without taking ownership of the file.
  ```
  value: JsonValue = json.loads("{\"enabled\":true}")
  with open("json-test-output.json", "w") as output:
    json.dump(value, output)
    output.write("\n")
  with open("json-test-output.json") as source:
    copy: JsonValue = json.load(source)
    assert copy.get("enabled").as_bool()
    assert source.read() == ""
