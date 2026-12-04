```
title: Reusable positional type annotation contracts
```

type List[element: Any]
type Set[element: Any]
type Tensor[dtype: Any, dims: Value[i64]+] | [dtype: Any, ...]
type DataFrame[columns: Field+] | [...]
