"""
title: Declarations that contribute to a module's annotation scope.
"""

from public import public

from astx.base import (
    ASTKind,
    DataType,
    ReprStruct,
    SourceLocation,
    StatementType,
)
from astx.tools.typing import typechecked


@public
@typechecked
class TypeAliasDecl(StatementType):
    """
    title: Associate a module-local spelling with a resolved type.
    attributes:
      kind: Alias declaration kind.
      name: Local annotation spelling.
      target: Concrete target type.
    """

    def __init__(
        self, name: str, target: DataType, *, loc: SourceLocation
    ) -> None:
        """
        title: Keep the declared name, target and physical source together.
        parameters:
          name: Declared name.
          target: Resolved target type.
          loc: Physical declaration location.
        """
        super().__init__(loc=loc)
        self.kind: ASTKind = ASTKind.TypeAliasDeclKind
        self.name: str = name
        self.target: DataType = target

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Represent the declared name and its concrete target.
        parameters:
          simplified: Whether to render the compact representation.
        returns: Structural representation of the alias.
        """
        return self._prepare_struct(
            f"TypeAliasDecl[{self.name}]",
            self.target.get_struct(simplified),
            simplified,
        )
