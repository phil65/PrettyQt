import ast
import enum
import io
import logging
from typing import ClassVar

from prettyqt import constants, core, gui, itemmodels
from prettyqt.utils import bidict


SOURCE_FONT = gui.Font.mono(as_qt=True)

NODE_MAP = bidict({
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.Div: "/",
    ast.Mod: "%",
    ast.Eq: "==",
    ast.In: "in",
    ast.Pow: "**",
    ast.MatMult: "@",
    ast.FloorDiv: "//",
    ast.BitAnd: "&",
    ast.BitOr: "|",
    ast.BitXor: "^",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Is: "is",
    ast.NotEq: "!=",
    ast.IsNot: "is not",
    ast.Not: "not ",
    ast.NotIn: "not in",
    ast.And: "and",
    ast.Or: "or",
    ast.Invert: "~",
    ast.LShift: "<<",
    ast.RShift: ">>",
})
# unary + and - share their symbol with Add / Sub (NODE_MAP is a bidict)
UNARY_OP_MAP = {ast.UAdd: "+", ast.USub: "-"}


logger = logging.getLogger(__name__)


# AstTokens library would be worth out checking for this model.


def _get_source_segment(lines: list[str], node: ast.AST) -> str | None:
    """Like ast.get_source_segment(), but on source already split into lines.

    The ast version splits the whole source on every call (milliseconds per cell
    for a large module).
    """
    lineno = getattr(node, "lineno", None)
    end_lineno = getattr(node, "end_lineno", None)
    col_offset = getattr(node, "col_offset", None)
    end_col_offset = getattr(node, "end_col_offset", None)
    if lineno is None or end_lineno is None or col_offset is None:
        return None
    if end_col_offset is None or end_lineno > len(lines):
        return None
    # offsets are UTF-8 byte offsets
    if lineno == end_lineno:
        return lines[lineno - 1].encode()[col_offset:end_col_offset].decode()
    first = lines[lineno - 1].encode()[col_offset:].decode()
    last = lines[end_lineno - 1].encode()[:end_col_offset].decode()
    return "".join([first, *lines[lineno : end_lineno - 1], last])


def _split_lines(code: str) -> list[str]:
    """Split like the tokenizer: only on LF, CR and CRLF (not on form feeds)."""
    return io.StringIO(code, newline="").readlines()


class AstModel(itemmodels.TreeModel):
    """Tree model to display an Abstract syntax tree.

    The model shows a tree of all nodes from an
    [abstract syntax tree](https://docs.python.org/3/library/ast.html#node-classes)
    They are part of the builtin `ast` module.

    ### Example:
    ```py
    import ast

    view = TreeView()
    code = pathlib.Path(__file__).read_text("utf-8)
    tree = ast.parse(code)
    model = AstModel(tree)
    view.set_model(model)
    ```
    """

    @core.Enum
    class Roles(enum.IntEnum):
        NodeRole = constants.USER_ROLE

    SUPPORTS = ast.AST
    HEADER: ClassVar = [
        "Node type",
        "Name",
        "Line range",
        "Column range",
        "Code segment",
        "Docstring",
    ]

    def __init__(self, ast_tree: ast.AST | str, **kwargs):
        super().__init__(None, **kwargs)
        self.ast_tree = None
        self.code = ""
        self._lines: list[str] = []
        self.set_ast(ast_tree)

    @classmethod
    def supports(cls, instance) -> bool:
        return isinstance(instance, ast.AST)

    def columnCount(self, parent=None):
        return len(self.HEADER) if self.ast_tree is not None else 0

    def _init_root_item(self, obj):
        if obj is None:  # no (valid) source yet: an empty model
            self._root_item = self.TreeItem(obj=None)
            self._root_item.children_fetched = True
            self.inspected_item = self._root_item
            return
        super()._init_root_item(obj)

    def set_ast(self, ast_tree: ast.AST | str = ""):
        """Set an AST tree for the model.

        Arguments:
            ast_tree: Abstract syntax tree
        """
        match ast_tree:
            case str():
                code = ast_tree
                try:
                    node = ast.parse(ast_tree)
                except SyntaxError as e:
                    logger.debug("caught %r when building AST", e)
                    return
            case ast.AST():
                code = ast.unparse(ast_tree)
                # makin a circle to make sure line numbers match (in the same mode).
                match ast_tree:
                    case ast.Expression():
                        node = ast.parse(code, mode="eval")
                    case ast.FunctionType():
                        node = ast.parse(code, mode="func_type")
                    case _:
                        node = ast.parse(code)
            case _:
                raise TypeError(ast_tree)
        node = ast.fix_missing_locations(node)
        with self.reset_model():
            self.ast_tree = node
            self._init_root_item(node)
            self.code = code
            self._lines = _split_lines(code)

    # def find_lineno(self, index):
    #     # not needed, thx to ast.fix_missing_locations
    #     while not hasattr(node := index.data(constants.USER_ROLE), "lineno"):
    #         index = index.parent()
    #     return node.lineno

    def headerData(
        self,
        section: int,
        orientation: constants.Orientation,
        role: constants.ItemDataRole = constants.DISPLAY_ROLE,
    ):
        match orientation, role:
            case constants.HORIZONTAL, constants.DISPLAY_ROLE if (
                0 <= section < len(self.HEADER)
            ):
                return self.HEADER[section]
        return None

    def data(self, index: core.ModelIndex, role=constants.DISPLAY_ROLE):  # noqa: PLR0911
        if not index.isValid():
            return None
        node = self.data_by_index(index).obj
        match role, index.column():
            case constants.DISPLAY_ROLE, 0:
                return type(node).__name__
            case constants.DISPLAY_ROLE, 1:
                match node:
                    case _ if type(node) in NODE_MAP:
                        return NODE_MAP[type(node)]
                    case _ if type(node) in UNARY_OP_MAP:
                        return UNARY_OP_MAP[type(node)]
                    case (
                        ast.Name(id=name)
                        | ast.arg(arg=name)
                        | ast.alias(name=name)
                        | ast.ClassDef(name=name)
                        | ast.FunctionDef(name=name)
                        | ast.AsyncFunctionDef(name=name)
                    ):
                        return name
                    case ast.Constant(value=value):
                        return repr(value)
            case constants.DISPLAY_ROLE, 2:
                if hasattr(node, "lineno"):
                    return (
                        f"{node.lineno} - {node.end_lineno}"
                        if node.lineno != node.end_lineno
                        else str(node.lineno)
                    )
                return None
            case constants.DISPLAY_ROLE, 3:
                if hasattr(node, "col_offset"):
                    return (
                        f"{node.col_offset} - {node.end_col_offset}"
                        if node.col_offset != node.end_col_offset
                        else str(node.col_offset)
                    )
                return None
            case constants.DISPLAY_ROLE, 4:
                return _get_source_segment(self._lines, node)
            case constants.FONT_ROLE, 4 | 5:
                return SOURCE_FONT
            case constants.DISPLAY_ROLE, 5:
                try:
                    return ast.get_docstring(node)
                except TypeError:
                    return None
            case self.Roles.NodeRole, _:
                return node
        return None

    def _fetch_object_children(self, item: AstModel.TreeItem) -> list[AstModel.TreeItem]:
        return [self.TreeItem(obj=i) for i in ast.iter_child_nodes(item.obj)]

    def _has_children(self, item: AstModel.TreeItem) -> bool:
        if item.obj is None:
            return False
        return any(True for _ in ast.iter_child_nodes(item.obj))

    def rename_variable(
        self,
        old: str,
        new: str,
        root_tree: ast.AST | None = None,
        ignore: list[str] | None = None,
        scope: list[str] | None = None,
    ):
        """Rename all identifiers named `old` to `new`.

        Arguments:
            old: identifier to rename
            new: new name
            root_tree: tree to modify (default: the tree of the model)
            ignore: names of function / class scopes to leave untouched
            scope: initial scope stack
        """
        top_level = root_tree is None
        root_tree = self.ast_tree if root_tree is None else root_tree
        if root_tree is None:
            return
        self._rename(root_tree, old, new, set(ignore or []), scope or ["main"])
        if top_level:
            self.set_ast(root_tree)

    def _rename(self, node: ast.AST, old: str, new: str, ignore: set[str], scope):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            scope = [*scope, node.name]
        for field, value in ast.iter_fields(node):
            if isinstance(node, ast.Constant):
                continue
            if value == old and isinstance(value, str) and not set(scope) & ignore:
                setattr(node, field, new)
            for child in value if isinstance(value, list) else [value]:
                if isinstance(child, ast.AST):
                    self._rename(child, old, new, ignore, scope)

    def get_variable_names(self):
        current_names = set()
        if self.ast_tree is None:
            return current_names
        for node in ast.walk(self.ast_tree):
            match node:
                case ast.Name(id=name) | ast.arg(arg=name):
                    current_names.add(name)
        return current_names


if __name__ == "__main__":
    import pathlib

    from prettyqt import widgets

    app = widgets.app()
    with app.debug_mode():
        view = widgets.TreeView()
        code = pathlib.Path(__file__).read_text("utf-8")
        tree = ast.parse(code)
        model = AstModel(tree)
        view.set_model(model)
        view.setEditTriggers(view.EditTrigger.AllEditTriggers)
        view.set_delegate("editor")
        view.resize(1000, 1000)
        view.show()
        with app.debug_mode():
            app.exec()
