"""
title: Discover and parse the physical sources of one logical Arx module.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import astx

from irx.analysis.aliases import ModuleAliasResolver
from irx.typecheck import typechecked
from public import private, public

from arx.exceptions import ParserException, SourceError
from arx.io import ArxIO
from arx.lexer import Lexer, TokenKind, TokenList
from arx.parser import Parser
from arx.parser.state import ModuleHeaders, SourceKind


@public
@typechecked
@dataclass(frozen=True)
class ModuleSources:
    """
    title: Keep the same-root implementation and interface together.
    attributes:
      implementation: Optional Arx implementation path.
      interface: Optional interface path.
      primary: Path used for module identity.
    """

    implementation: Path | None
    interface: Path | None

    def __post_init__(self) -> None:
        """
        title: Require at least one physical source.
        """
        if self.implementation is None and self.interface is None:
            raise ValueError("a module requires a source")
        if self.implementation and self.interface:
            if self.implementation.with_suffix(".xi") != self.interface:
                raise ValueError(
                    "module sources must share their directory and stem"
                )

            for path in (self.implementation, self.interface):
                if path.resolve() != path.parent.resolve() / path.name:
                    raise SourceError(
                        f"paired source redirects from its source root: {path}"
                    )

    @property
    def primary(self) -> Path:
        """
        title: Return the entry used for module identity and relative
          imports.
        returns: The implementation path, or the interface for an
          interface-only module.
        """
        if self.implementation is not None:
            return self.implementation
        assert self.interface is not None
        return self.interface


@public
@typechecked
def sources_at_stem(stem: Path) -> ModuleSources | None:
    """
    title: Discover the available suffixes without crossing a directory.
    parameters:
      stem: Module path without an extension.
    returns: Available sources, or None when both suffixes are absent.
    """
    implementation = stem.with_suffix(".x")
    interface = stem.with_suffix(".xi")
    implementation_exists = implementation.is_file()
    interface_exists = interface.is_file()
    if not implementation_exists and not interface_exists:
        return None
    return ModuleSources(
        implementation if implementation_exists else None,
        interface if interface_exists else None,
    )


@public
@typechecked
def find_module_sources(
    root: Path, relative: Path, *, module_name: str | None = None
) -> ModuleSources | None:
    """
    title: Select a flat module or package initializer at one search root.
    parameters:
      root: The selected search root.
      relative: Module path relative to that root.
      module_name: Logical module name.
    returns: The selected sources, or None when the module is absent.
    """
    if relative == Path("."):
        return sources_at_stem(root / "__init__")
    stem = root / relative
    flat = sources_at_stem(stem)
    package = sources_at_stem(stem / "__init__")
    if flat and package:
        name = module_name or ".".join(relative.parts)
        raise LookupError(
            f"ambiguous module specifier '{name}': "
            f"both '{flat.primary}' and '{package.primary}' exist"
        )
    return flat or package


@public
@typechecked
def sources_for_file(path: Path) -> ModuleSources:
    """
    title: Pair an explicitly selected input with its own sibling.
    parameters:
      path: Physical input path.
    returns: The requested input and its optional sibling.
    """
    if path.suffix not in {".x", ".xi"} or not path.is_file():
        return (
            ModuleSources(None, path)
            if path.suffix == ".xi"
            else ModuleSources(path, None)
        )
    sibling = path.with_suffix(".xi" if path.suffix == ".x" else ".x")
    companion = sibling if sibling.is_file() else None
    return (
        ModuleSources(path, companion)
        if path.suffix == ".x"
        else ModuleSources(companion, path)
    )


@public
@typechecked
def parse_module_sources(
    sources: ModuleSources,
    module_name: str,
    *,
    builtin_types: dict[str, astx.DataType] | None = None,
) -> astx.Module:
    """
    title: Tokenize each physical input once and parse one module.
    parameters:
      sources: Physical sources chosen at the same root.
      module_name: Logical module name.
      builtin_types: Types supplied by the trusted host for this module.
    returns: One logical module.
    """
    parts = [(kind, tokens) for kind, _, tokens in lex_module_sources(sources)]
    return parse_module_parts(parts, module_name, builtin_types=builtin_types)


@public
@typechecked
def lex_module_sources(
    sources: ModuleSources,
) -> Iterator[tuple[SourceKind, str, TokenList]]:
    """
    title: Read each source once and yield its text and located token stream.
    parameters:
      sources: Physical sources chosen at the same root.
    returns: Source kind, text and tokens for each selected input.
    """
    for kind, path in (
        (SourceKind.INTERFACE, sources.interface),
        (SourceKind.IMPLEMENTATION, sources.implementation),
    ):
        if path is not None:
            ArxIO.file_to_buffer(str(path))
            yield kind, ArxIO.buffer.buffer, Lexer(source_name=str(path)).lex()


@public
@typechecked
def parse_module_parts(
    parts: list[tuple[SourceKind, TokenList]],
    module_name: str,
    *,
    builtin_types: dict[str, astx.DataType] | None = None,
) -> astx.Module:
    """
    title: Parse physical token streams in a single logical declaration scope.
    parameters:
      parts: Located physical token streams.
      module_name: Logical module name.
      builtin_types: Types supplied by the trusted host for this module.
    returns: One module containing the collected declarations and statements.
    """
    if len(parts) == 1:
        kind, tokens = parts[0]
        return Parser().parse(
            tokens, module_name, builtin_types=builtin_types, source_kind=kind
        )
    headers, aliases = collect_headers(parts, builtin_types)
    result = astx.Module(module_name)
    result.type_aliases = aliases
    bindings: dict[str, astx.SourceLocation] = {
        alias.name: alias.loc for alias in aliases
    }
    imported: dict[str, set[tuple[int, str, str]]] = {}
    for kind, tokens in parts:
        part = Parser(headers=headers).parse(
            tokens, module_name, source_kind=kind, builtin_types=builtin_types
        )
        for node in part.nodes:
            if isinstance(node, (astx.ImportStmt, astx.ImportFromStmt)):
                names: list[astx.AliasExpr] = []
                for alias in node.names:
                    local = alias.asname or alias.name.split(".")[0]
                    key = (
                        (node.level, node.module or "", alias.name)
                        if isinstance(node, astx.ImportFromStmt)
                        else (-1, "", alias.name)
                    )
                    previous = imported.setdefault(local, set())
                    if key in previous:
                        continue
                    shared_namespace = (
                        isinstance(node, astx.ImportStmt)
                        and not alias.asname
                        and all(
                            item[0] == -1 and item[2].split(".")[0] == local
                            for item in previous
                        )
                    )
                    if local in bindings and not (
                        previous and shared_namespace
                    ):
                        duplicate(local, bindings[local], alias.loc)
                    previous.add(key)
                    bindings[local] = alias.loc
                    names.append(alias)
                if not names:
                    continue
                node.names = names
            else:
                declaration = (
                    node.prototype
                    if isinstance(node, astx.FunctionDef)
                    else node
                )
                if isinstance(
                    declaration,
                    (
                        astx.FunctionPrototype,
                        astx.ClassDefStmt,
                        astx.ClassInterfaceDecl,
                        astx.AnnotationContractDecl,
                        astx.StructDefStmt,
                        astx.VariableDeclaration,
                    ),
                ):
                    name = declaration.name
                    if (
                        name in bindings
                        and bindings[name].source_name
                        != declaration.loc.source_name
                    ):
                        duplicate(name, bindings[name], declaration.loc)
                    bindings[name] = declaration.loc
            result.nodes.append(node)
    return result


@private
@typechecked
def duplicate(
    name: str, first: astx.SourceLocation, second: astx.SourceLocation
) -> None:
    """
    title: Report both physical declarations of a conflicting name.
    parameters:
      name: Declared name.
      first: Location of the first declaration.
      second: Location of the conflicting declaration.
    """
    raise ParserException(
        f"duplicate declaration '{name}', previously declared at "
        f"{first.source_name}:{first.line}:{first.col}",
        second,
    )


@private
@typechecked
def collect_headers(
    parts: list[tuple[SourceKind, TokenList]],
    builtin_types: dict[str, astx.DataType] | None,
) -> tuple[ModuleHeaders, tuple[astx.TypeAliasDecl, ...]]:
    """
    title: Collect shared names before parsing either module body.
    parameters:
      parts: Located physical token streams.
      builtin_types: Types supplied by the trusted host for this module.
    returns: Shared parser headers and resolved alias declarations.
    """
    headers = ModuleHeaders()
    entries: dict[str, TokenList] = {}
    locations: dict[str, astx.SourceLocation] = {}
    for _, stream in parts:
        for index in range(len(stream.tokens) - 1):
            token = stream.tokens[index]
            if token.location.col != 1:
                continue
            following = stream.tokens[index + 1]
            if token.kind == TokenKind.kw_import:
                cursor = TokenList(stream.tokens)
                cursor.position = index
                cursor.get_next_token()
                parser = Parser(cursor)
                try:
                    node = parser.parse_import_stmt()
                except ParserException as err:
                    raise err.attach_location(
                        cursor.cur_tok.location
                    ) from None
                headers.imports[id(token)] = (node, cursor.position - 1)
                continue
            is_class = token.kind == TokenKind.kw_class
            if not is_class and not (
                token.kind == TokenKind.identifier
                and token.value == "type"
                and index + 2 < len(stream.tokens)
                and following.location.line == token.location.line
            ):
                continue
            if following.kind != TokenKind.identifier:
                continue
            name = str(following.value)
            if name in locations:
                duplicate(name, locations[name], token.location)
            locations[name] = token.location
            if is_class:
                headers.classes.add(name)
            elif stream.tokens[index + 2].value == "=":
                cursor = TokenList(stream.tokens)
                cursor.position = index
                cursor.get_next_token()
                entries[name] = cursor

    alias_parser = Parser(headers=headers)
    alias_parser.apply_module_headers(headers)
    alias_parser.builtin_type_bindings.update(builtin_types or {})

    def load_alias(name: str) -> astx.TypeAliasDecl:
        """
        title: Parse one alias against other declarations in the same module.
        parameters:
          name: Declared name.
        returns: A located alias declaration.
        """
        cursor = entries[name]
        token = cursor.cur_tok
        previous = alias_parser.tokens
        alias_parser.tokens = cursor
        try:
            alias_parser.parse_type_alias_decl()
        except ParserException as err:
            raise err.attach_location(cursor.cur_tok.location) from None
        finally:
            alias_parser.tokens = previous
        headers.alias_ends[id(token)] = cursor.position - 1
        return astx.TypeAliasDecl(
            name, alias_parser.type_aliases[name], loc=token.location
        )

    resolver = ModuleAliasResolver(load_alias)

    def lookup(name: str) -> astx.DataType | None:
        """
        title: Resolve a known alias at the point its target is needed.
        parameters:
          name: Declared name.
        returns: The resolved target of a known alias.
        """
        if name not in entries:
            return None
        try:
            return resolver.resolve(name).target
        except (ValueError, RecursionError) as err:
            raise ParserException(str(err), locations[name]) from None

    headers.alias_lookup = lookup
    for name in entries:
        lookup(name)
    headers.alias_lookup = None
    headers.aliases = {
        name: alias.target for name, alias in resolver.resolved.items()
    }
    return headers, tuple(resolver.resolved.values())
