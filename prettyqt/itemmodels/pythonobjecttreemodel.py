import builtins
from collections.abc import Mapping
import contextlib
from difflib import SequenceMatcher
import inspect
from itertools import islice
import logging
import pprint
import reprlib
from typing import TYPE_CHECKING, ClassVar

from prettyqt import constants, core, gui, itemmodels


if TYPE_CHECKING:
    from collections.abc import Callable


logger = logging.getLogger(__name__)


_ALL_PREDICATES = (
    inspect.isgenerator,
    inspect.istraceback,
    inspect.isframe,
    inspect.iscode,
    inspect.isabstract,
    inspect.isgetsetdescriptor,
    inspect.ismemberdescriptor,
)


TYPE_CHECK: dict[Callable, str] = {
    inspect.isasyncgen: "Async generator",
    inspect.ismethoddescriptor: "Method descriptor",
    inspect.ismethod: "Method",
    inspect.isfunction: "Function",
    inspect.isgeneratorfunction: "Generator function",
    inspect.isclass: "Class",
    inspect.ismodule: "Module",
    inspect.isdatadescriptor: "Data descriptor",
    inspect.isbuiltin: "Builtin",
}


def _safe_text(func: Callable[[object], str], obj: object) -> str:
    """Call a str()-like function, show an exception instead of raising it."""
    try:
        return func(obj)
    except Exception as e:  # noqa: BLE001
        return f"<{type(e).__name__}: {e}>"


#: Maximum length of the Str / Repr / Pretty print texts.
MAX_TEXT_LENGTH = 1000
_FILL = "..."


def _cut(text: str, max_length: int) -> str:
    """Cut text to max_length characters, marking the cut with an ellipsis."""
    if len(text) <= max_length:
        return text
    return text[: max(max_length - len(_FILL), 0)] + _FILL


class _BoundedRepr(reprlib.Repr):
    """A reprlib.Repr for display texts of arbitrary objects.

    Stops producing element reprs once about max_length characters are built, so the
    repr of a huge container stays cheap. Containers show their own order (no
    sorting of dicts and sets), a raising __repr__ shows the exception.
    """

    def __init__(self, max_length: int = MAX_TEXT_LENGTH, indent: int | None = None):
        super().__init__(
            maxlevel=6,
            maxtuple=100,
            maxlist=100,
            maxarray=100,
            maxdict=50,
            maxset=100,
            maxfrozenset=100,
            maxdeque=100,
            maxstring=max_length,
            maxlong=max_length,
            maxother=max_length,
            fillvalue=_FILL,
            indent=indent,
        )
        self.max_length = max_length
        self._budget = max_length

    def repr(self, x) -> str:
        self._budget = self.max_length
        return _cut(super().repr(x), self.max_length)

    def repr1(self, x, level: int) -> str:
        if self._budget <= 0:
            return self.fillvalue
        text = super().repr1(x, level)
        self._budget -= len(text) + 2
        return text

    def _join_pieces(self, pieces: list[str], level: int) -> str:
        if self.indent is None:
            return ", ".join(pieces)
        if not pieces:
            return ""
        indent = " " * self.indent if isinstance(self.indent, int) else self.indent
        sep = ",\n" + (self.maxlevel - level + 1) * indent
        return sep.join(("", *pieces, ""))[1 : -len(indent) or None]

    def _bounded_iterable(
        self, x, level: int, left: str, right: str, maxiter: int, trail: str = ""
    ) -> str:
        """Like reprlib's iterable repr, but stops when the length budget is used."""
        n = len(x)
        if level <= 0 and n:
            return left + self.fillvalue + right
        pieces = []
        for elem in islice(x, maxiter):
            if self._budget <= 0:
                break
            pieces.append(self.repr1(elem, level - 1))
        if len(pieces) < n:
            pieces.append(self.fillvalue)
        if n == 1 and trail and self.indent is None:
            right = trail + right
        return left + self._join_pieces(pieces, level) + right

    def repr_tuple(self, x, level: int) -> str:
        return self._bounded_iterable(x, level, "(", ")", self.maxtuple, ",")

    def repr_list(self, x, level: int) -> str:
        return self._bounded_iterable(x, level, "[", "]", self.maxlist)

    def repr_deque(self, x, level: int) -> str:
        return self._bounded_iterable(x, level, "deque([", "])", self.maxdeque)

    def repr_set(self, x, level: int) -> str:
        # in iteration order: sorting would touch every element
        if not x:
            return "set()"
        return self._bounded_iterable(x, level, "{", "}", self.maxset)

    def repr_frozenset(self, x, level: int) -> str:
        if not x:
            return "frozenset()"
        return self._bounded_iterable(x, level, "frozenset({", "})", self.maxfrozenset)

    def repr_dict(self, x, level: int) -> str:
        # in insertion order, like repr(): sorting would touch every key
        if not x:
            return "{}"
        if level <= 0:
            return "{" + self.fillvalue + "}"
        pieces = []
        for key, value in islice(x.items(), self.maxdict):
            if self._budget <= 0:
                break
            pieces.append(f"{self.repr1(key, level - 1)}: {self.repr1(value, level - 1)}")
        if len(pieces) < len(x):
            pieces.append(self.fillvalue)
        return "{" + self._join_pieces(pieces, level) + "}"

    def repr_instance(self, x, level: int) -> str:
        text = _safe_text(builtins.repr, x)
        if len(text) > self.maxother:
            i = max(0, (self.maxother - len(_FILL)) // 2)
            j = max(0, self.maxother - len(_FILL) - i)
            text = text[:i] + self.fillvalue + text[len(text) - j :]
        return text


def _bounded_repr(obj: object, max_length: int = MAX_TEXT_LENGTH) -> str:
    """repr() cut to max_length; containers are not formatted beyond that."""
    return _safe_text(_BoundedRepr(max_length).repr, obj)


def _bounded_str(obj: object, max_length: int = MAX_TEXT_LENGTH) -> str:
    """str() cut to max_length; containers are not formatted beyond that."""
    if type(obj) is str:
        return _cut(obj, max_length)
    if type(obj).__str__ is object.__str__:  # str() is repr()
        return _bounded_repr(obj, max_length)
    return _cut(_safe_text(str, obj), max_length)


def _bounded_pformat(obj: object, max_length: int = MAX_TEXT_LENGTH, indent: int = 4):
    """pprint.pformat for objects with a short repr, an indented bounded repr else."""
    text = _bounded_repr(obj, max_length)
    if _FILL in text:  # truncated (or contains "..."): pformat could be huge
        return _safe_text(_BoundedRepr(max_length, indent=indent).repr, obj)
    try:
        return _cut(pprint.PrettyPrinter(indent=indent).pformat(obj), max_length)
    except Exception:  # noqa: BLE001
        return text  # shows which element's repr raises


def _get_members(obj: object) -> list[tuple[str, object]]:
    """Like inspect.getmembers, but an attribute raising an error keeps the others.

    The attribute is listed with the exception as its value.
    """
    try:
        return inspect.getmembers(obj)
    except Exception:  # noqa: BLE001
        logger.debug("could not get members of %r, falling back to dir()", obj)
    try:
        names = dir(obj)
    except Exception:  # noqa: BLE001
        logger.debug("could not get members of %r", obj)
        return []
    members = []
    for name in names:
        try:
            value = getattr(obj, name)
        except AttributeError:
            continue
        except Exception as e:  # noqa: BLE001
            value = e
        members.append((name, value))
    return members


def _shown_name(name: object) -> object:
    """The display value of a name, dict keys without a text of their own as repr."""
    return repr(name) if name is None or name is False or name == "" else name


class NameColumn(itemmodels.ColumnItem):
    name = "Name"
    doc = "The name of the object."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                return _shown_name(item.obj_name) if item.obj_path else "<root>"
            case constants.FOREGROUND_ROLE:
                return gui.QColor("green") if callable(item.obj) else None
            case constants.FONT_ROLE:
                if (
                    item.is_attribute
                    and item.obj_name.startswith("__")
                    and item.obj_name.endswith("__")
                ):
                    font = gui.QFont()
                    font.setItalic(True)
                    return font
                return None
            case constants.USER_ROLE:
                return item


class DescriptionColumn(itemmodels.ColumnItem):
    name = "Description"
    doc = "Description of the object."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                return next(
                    (v for k, v in TYPE_CHECK.items() if k(item.obj)), "Attribute"
                )


class PathColumn(itemmodels.ColumnItem):
    name = "Path"
    doc = "A path to the data: e.g. var[1]['a'].item"

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                return item.obj_path or "<root>"


class StrColumn(itemmodels.ColumnItem):
    name = "Str"
    doc = "The string representation of the object using the str() function."
    # line_wrap = "boundary_or_anywhere"
    max_length = MAX_TEXT_LENGTH

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                return _bounded_str(item.obj, self.max_length)


class ReprColumn(itemmodels.ColumnItem):
    name = "Repr"
    doc = "The string representation of the object using the repr() function."
    # line_wrap = "boundary_or_anywhere"
    max_length = MAX_TEXT_LENGTH

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                return _bounded_repr(item.obj, self.max_length)


class TypeColumn(itemmodels.ColumnItem):
    name = "Type"
    doc = "Type of the object determined using the builtin type() function."
    # line_wrap = "boundary_or_anywhere"

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                return str(type(item.obj))


class ClassColumn(itemmodels.ColumnItem):
    name = "Class"
    doc = "Class name of the object."
    # line_wrap = "boundary_or_anywhere"

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                return type(item.obj).__name__


class LengthColumn(itemmodels.ColumnItem):
    name = "Length"
    doc = "Length of the object if available."
    # line_wrap = "boundary_or_anywhere"

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                with contextlib.suppress(Exception):
                    return str(len(item.obj))


class IdColumn(itemmodels.ColumnItem):
    name = "Id"
    doc = "The identifier of the object calculated using the id() function."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                return f"0x{id(item.obj):X}"


class AttributeColumn(itemmodels.ColumnItem):
    name = "Attribute"
    doc = "Whether the object is an attribute."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.CHECKSTATE_ROLE:
                return self.to_checkstate(bool(item.is_attribute))


class IsCallableColumn(itemmodels.ColumnItem):
    name = "Is callable"
    doc = "Whether the object is an callable (like functions or classes)."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.CHECKSTATE_ROLE:
                return self.to_checkstate(callable(item.obj))


class IsRoutineColumn(itemmodels.ColumnItem):
    name = "Is routine"
    doc = "True if the object is a user-defined or built-in function or method."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.CHECKSTATE_ROLE:
                return self.to_checkstate(inspect.isroutine(item.obj))


class IsBuiltinColumn(itemmodels.ColumnItem):
    name = "Builtin"
    doc = "True if the object is a user-defined or built-in function or method."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.CHECKSTATE_ROLE:
                return self.to_checkstate(inspect.isbuiltin(item.obj))


class PredicateColumn(itemmodels.ColumnItem):
    name = "Predicate"

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                return ", ".join(
                    pred.__name__ for pred in _ALL_PREDICATES if pred(item.obj)
                )


class PrettyPrintColumn(itemmodels.ColumnItem):
    name = "Pretty print"
    doc = "Pretty printed representation of the object using the pprint module."
    indent = 4
    max_length = MAX_TEXT_LENGTH

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                return _bounded_pformat(item.obj, self.max_length, self.indent)


class DocStringColumn(itemmodels.ColumnItem):
    name = "Docstring"
    doc = "Docstring from source code."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                with contextlib.suppress(Exception):
                    return inspect.getdoc(item.obj)


class CommentsColumn(itemmodels.ColumnItem):
    name = "Comments"
    doc = "Comments above the object's definition."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                with contextlib.suppress(Exception):
                    return inspect.getcomments(item.obj)


class ModuleColumn(itemmodels.ColumnItem):
    name = "Module"
    doc = "Module of given object."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                with contextlib.suppress(Exception):
                    module = inspect.getmodule(item.obj)
                    return module.__name__ if module else None


class FileColumn(itemmodels.ColumnItem):
    name = "File"
    doc = "File of the given object."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                with contextlib.suppress(Exception):
                    return inspect.getfile(item.obj)


class SourceFileColumn(itemmodels.ColumnItem):
    name = "SourceFile"
    doc = "Source file of given object."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                with contextlib.suppress(Exception):
                    return inspect.getsourcefile(item.obj)


class SourceCodeColumn(itemmodels.ColumnItem):
    name = "SourceCode"
    doc = "Source code of given object."

    def get_data(self, item, role: constants.ItemDataRole = constants.DISPLAY_ROLE):
        match role:
            case constants.DISPLAY_ROLE:
                with contextlib.suppress(Exception):
                    return inspect.getsource(item.obj)


class PythonObjectTreeItem(itemmodels.ColumnItemModel.TreeItem):
    """Tree node class that can be used to build trees of objects."""

    # __slots__ = ("obj_name", "obj_path", "is_attribute")

    def __init__(
        self,
        obj,
        name: str = "",
        obj_path="",
        is_attribute: bool = False,
        parent: PythonObjectTreeItem | None = None,
    ):
        super().__init__(obj, parent=parent)
        self.obj_name = name
        self.obj_path = str(obj_path)
        self.is_attribute = is_attribute


class PythonObjectTreeModel(itemmodels.ColumnItemModel):
    TreeItem = PythonObjectTreeItem
    IS_RECURSIVE = True
    ICON = "mdi.python"
    SUPPORTS = object
    COLUMNS: ClassVar = [
        NameColumn,
        DescriptionColumn,
        PathColumn,
        StrColumn,
        ReprColumn,
        LengthColumn,
        TypeColumn,
        ClassColumn,
        IdColumn,
        AttributeColumn,
        IsCallableColumn,
        IsRoutineColumn,
        IsBuiltinColumn,
        PredicateColumn,
        ModuleColumn,
        # FileColumn,
        # SourceFileColumn,
    ]

    def __init__(self, obj, parent=None):
        super().__init__(obj, self.COLUMNS, show_root=False, parent=parent)

    @classmethod
    def supports(cls, instance) -> bool:
        return True

    def get_path_for_index(self, index: core.ModelIndex) -> str:
        """Get the path for the object referenced by index.

        ### Example:
        ```
        An.example = {"a": [b, c, {"d": e}]} -> path of e: An.example["a"][2]["d"]
        ```
        """
        if not index.isValid():
            return ""
        return self.data_by_index(index).obj_path

    def _fetch_object_children(
        self, treeitem: PythonObjectTreeItem
    ) -> list[PythonObjectTreeItem]:
        """Fetch the children of a Python object.

        Returns: list of PythonObjectTreeItems
        """
        obj_children = []
        path_strings = []
        obj = treeitem.obj
        obj_path = treeitem.obj_path
        if isinstance(obj, list | tuple | set | frozenset):
            obj_children = [(str(i), j) for i, j in enumerate(obj)]
            path_strings = [f"{obj_path}[{i}]" for i, _ in obj_children]
        elif isinstance(obj, Mapping):
            obj_children = list(obj.items())
            path_strings = [f"{obj_path}[{key!r}]" for key, _ in obj_children]

        is_attr_list = [False] * len(obj_children)

        # Object attributes
        members = sorted(_get_members(obj), key=lambda x: x[0])
        for attr_name, attr_value in members:
            obj_children.append((attr_name, attr_value))
            path_strings.append(f"{obj_path}.{attr_name}" if obj_path else attr_name)
            is_attr_list.append(True)

        return [
            PythonObjectTreeItem(obj=val, name=name, obj_path=p, is_attribute=is_attr)
            for (name, val), p, is_attr in zip(obj_children, path_strings, is_attr_list)
        ]

    def _aux_refresh_tree(self, tree_index: core.ModelIndex):
        """Refresh the tree nodes recursively, auxiliary.

        If the underlying Python object has been changed, we don't want to delete the old
        tree model and create a new one from scratch because this loses all information
        about which nodes are fetched and expanded. Instead the old tree model is updated.
        Using the difflib from the standard library it is determined for a parent node
        which child nodes should be added or removed. This is done based on the node names
        only, not on the node contents (the underlying Python objects). Testing the
        underlying nodes for equality is potentially slow. It is faster to let the
        refreshNode function emit the dataChanged signal for all cells.
        """
        tree_item = self.data_by_index(tree_index)
        if not tree_item.children_fetched:
            return
        old_items = tree_item.children
        new_items = self._fetch_object_children(tree_item)

        old_item_names = [(item.obj_name, item.is_attribute) for item in old_items]
        new_item_names = [(item.obj_name, item.is_attribute) for item in new_items]
        seq_matcher = SequenceMatcher(
            isjunk=None, a=old_item_names, b=new_item_names, autojunk=False
        )
        opcodes = seq_matcher.get_opcodes()

        logger.debug("(reversed) opcodes: %s", list(reversed(opcodes)))

        for tag, i1, i2, j1, j2 in reversed(opcodes):
            match tag:
                case "equal":
                    # when node names are equal is aux_refresh_tree called recursively.
                    for old_row, new_row in zip(
                        range(i1, i2), range(j1, j2), strict=True
                    ):
                        old_items[old_row].obj = new_items[new_row].obj
                        child_index = self.index(old_row, 0, parent=tree_index)
                        self._aux_refresh_tree(child_index)
                    top_left = self.index(i1, 0, tree_index)
                    bottom_right = self.index(i2 - 1, self.columnCount() - 1, tree_index)
                    self.dataChanged.emit(top_left, bottom_right)

                case "replace":
                    # Remove the old item and insert the new. The old item may have child
                    # nodes which indices must be removed by Qt, otherwise it crashes.
                    with self.remove_rows(i1, i2 - 1, tree_index):
                        tree_item.remove_children(i1, i2 - i1)
                    with self.insert_rows(i1, i1 + j2 - j1 - 1, tree_index):
                        tree_item.insert_children(i1, new_items[j1:j2])

                case "delete":
                    with self.remove_rows(i1, i2 - 1, tree_index):
                        tree_item.remove_children(i1, i2 - i1)

                case "insert":
                    with self.insert_rows(i1, i1 + j2 - j1 - 1, tree_index):
                        tree_item.insert_children(i1, new_items[j1:j2])
                case _:
                    msg = f"Invalid tag: {tag}"
                    raise ValueError(msg)

    def refresh_tree(self):
        """Refresh the tree model from the underlying root object.

        Keeps fetched / expanded nodes, emits dataChanged for all fetched rows.
        """
        if self._show_root:
            index = self.createIndex(0, 0, self.inspected_item)
            self.dataChanged.emit(index, self.index(0, self.columnCount() - 1))
        else:
            index = core.ModelIndex()
        self._aux_refresh_tree(index)


if __name__ == "__main__":
    from prettyqt import widgets

    app = widgets.app()
    with app.debug_mode():
        obj = dict(a=[0, 1, 2, 3, dict(b=5)], b={"test": {"test2": 5}})
        model = PythonObjectTreeModel(obj)
        obj_tree = widgets.TreeView()
        obj_tree.setRootIsDecorated(True)
        obj_tree.setAlternatingRowColors(True)
        obj_tree.set_model(model)
        obj_tree.selectionModel().currentRowChanged.connect(model.get_path_for_index)
        obj_tree.set_selection_behavior("rows")
        obj_tree.setUniformRowHeights(True)
        obj_tree.show()
        app.exec()
