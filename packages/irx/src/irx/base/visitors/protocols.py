"""
title: Shared typing protocols for IRx visitors.
"""

from __future__ import annotations

from typing import Callable, Protocol, TypeVar, cast, overload

import astx

from public import private, public

from irx.typecheck import typechecked


@public
class BaseVisitorProtocol(Protocol):
    """
    title: Minimal typing contract shared by IRx visitors.
    """

    def visit(self, _node: astx.AST, /) -> None:
        """
        title: Visit AST nodes.
        parameters:
          _node: Syntax node to process.
        """
        ...


HandlerT = TypeVar("HandlerT")
NodeT = TypeVar("NodeT", bound=astx.AST)


VisitorT_contra = TypeVar("VisitorT_contra", contravariant=True)


@private
class VisitMethod(Protocol[VisitorT_contra]):
    """
    title: Bind visitor calls and expose class-level registration.
    """

    def dispatch(
        self, method: Callable[[HandlerT, NodeT], None], /
    ) -> Callable[[HandlerT, astx.AST], None]:
        """
        title: Register one typed overload in the open dispatch family.
        summary: Plum exposes a dynamic multimethod, not this single signature.
        parameters:
          method: Method.
        returns: 'Result of this operation: register one typed overload in
          the open dispatch family.'
        """
        ...

    def __call__(self, _visitor: VisitorT_contra, node: astx.AST, /) -> None:
        """
        title: Call the fallback or a registered handler.
        parameters:
          _visitor: Visitor receiving the call.
          node: AST node to visit.
        """
        ...

    @overload
    def __get__(
        self, _instance: None, owner: type, /
    ) -> VisitMethod[VisitorT_contra]:
        """
        title: Expose the registrar on the visitor class.
        parameters:
          _instance: Absent for class access.
          owner: Visitor class.
        returns: Unbound multimethod with overload registration.
        """
        ...

    @overload
    def __get__(
        self, _instance: VisitorT_contra, owner: type, /
    ) -> Callable[[astx.AST], None]:
        """
        title: Bind the visitor for instance calls.
        parameters:
          _instance: Visitor receiving the call.
          owner: Visitor class.
        returns: Method accepting an AST node.
        """
        ...

    def __get__(
        self, _instance: VisitorT_contra | None, owner: type, /
    ) -> VisitMethod[VisitorT_contra] | Callable[[astx.AST], None]:
        """
        title: Describe the runtime signature shared by the two overloads.
        parameters:
          _instance: Visitor for a bound call, or None on class access.
          owner: Visitor class.
        returns: Unbound registrar or bound visitor method.
        """
        ...


@private
@typechecked
def typed_visit(
    method: Callable[[HandlerT, astx.AST], None],
) -> VisitMethod[HandlerT]:
    """
    title: Expose the descriptor returned by Plum's dispatch decorator.
    parameters:
      method: Decorated fallback accepting any AST node.
    returns: The original multimethod, with its registration and binding types.
    """
    return cast("VisitMethod[HandlerT]", method)
