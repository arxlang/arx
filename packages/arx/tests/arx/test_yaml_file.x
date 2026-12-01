```
title: Compiled YAML text file test
summary: Read and write YAML using the POSIX file interface.
```

import yaml from stdlib
import YamlValue from stdlib.yaml


fn test_yaml_files() -> none:
  value: YamlValue = yaml.loads("enabled: true")
  with open("yaml-test-output.yaml", "w") as output:
    yaml.dump(value, output)
    output.write("\n")
  with open("yaml-test-output.yaml") as source:
    assert yaml.load(source).get("enabled").as_bool()
    assert source.read() == ""
