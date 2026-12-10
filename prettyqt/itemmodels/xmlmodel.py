import enum
import io
import logging
from typing import Any, ClassVar
import xml.etree.ElementTree as ET

from prettyqt import constants, core, itemmodels
from prettyqt.utils import datatypes


logger = logging.getLogger(__name__)

type XmlInput = (
    str
    | bytes
    | io.StringIO
    | datatypes.IsTreeIterator
    | ET.ElementTree[Any]
    | ET.Element
)


def _get_node_name(node: Any) -> str:
    """Return the tag of an element, or a DOM-like name for comments, PIs, entities.

    Works for ElementTree and lxml nodes (their tag is a factory function there).
    """
    tag = node.tag
    if isinstance(tag, str):
        return tag
    match getattr(tag, "__name__", ""):
        case "Comment":
            return "#comment"
        case "ProcessingInstruction" | "PI":
            return getattr(node, "target", None) or "#processing-instruction"
        case "Entity":
            return f"&{node.name};"
    return str(tag)


class XmlColumnItem(itemmodels.ColumnItem):
    def get_data(self, item: XmlModel.TreeItem, role: constants.ItemDataRole):
        match role:
            case XmlModel.Roles.NodeRole:
                return item.obj


class TagColumn(XmlColumnItem):
    name = "Tag"
    doc = "Tag"

    def get_data(self, item: XmlModel.TreeItem, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return _get_node_name(item.obj)
        return super().get_data(item, role)


class TextColumn(XmlColumnItem):
    name = "Text"
    doc = "Text"

    def get_data(self, item: XmlModel.TreeItem, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return item.obj.text
        return super().get_data(item, role)


class TailColumn(XmlColumnItem):
    name = "Tail"
    doc = "Tail"

    def get_data(self, item: XmlModel.TreeItem, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                return item.obj.tail
        return super().get_data(item, role)


class AttributeColumn(XmlColumnItem):
    name = "Attribute"
    doc = "Attribute"

    def get_data(self, item: XmlModel.TreeItem, role: constants.ItemDataRole):
        match role:
            case constants.DISPLAY_ROLE:
                attrib = item.obj.attrib
                return " ".join(f"{k}={v!r}" for k, v in attrib.items())
            case constants.USER_ROLE:
                return dict(item.obj.attrib)
        return super().get_data(item, role)


class BaseXmlModel(itemmodels.ColumnItemModel):
    ICON = "mdi.xml"
    COLUMNS: ClassVar = [TagColumn, TextColumn, TailColumn, AttributeColumn]

    def __init__(self, obj, show_root: bool = True, **kwargs):
        super().__init__(obj=obj, columns=self.COLUMNS, show_root=show_root, **kwargs)

    class Roles(enum.IntEnum):
        NodeRole = constants.USER_ROLE + 24245

    def _has_children(self, item: XmlModel.TreeItem) -> bool:
        return len(item.obj) > 0

    def _fetch_object_children(self, item: XmlModel.TreeItem) -> list[XmlModel.TreeItem]:
        return [self.TreeItem(obj=i) for i in item.obj]


class XmlModel(BaseXmlModel):
    """Xml model for the builtin ElementTree. Child items are created lazily.

    Model cant be modified, that only really makes sense for a full DOM implementation.
    """

    SUPPORTS = (
        io.StringIO | str | bytes | datatypes.IsTreeIterator | ET.ElementTree | ET.Element
    )

    def __init__(
        self,
        obj: XmlInput,
        show_root: bool = True,
        **kwargs,
    ):
        super().__init__(obj=self._parse(obj), show_root=show_root, **kwargs)

    def set_root_item(self, obj: XmlInput):
        """Show new xml (same input types as the constructor). Resets the model."""
        super().set_root_item(self._parse(obj))

    @staticmethod
    def _parse(obj: XmlInput) -> ET.Element:
        match obj:
            case io.StringIO():
                return ET.parse(obj).getroot()
            case str() | bytes():
                return ET.fromstring(obj)
            case ET.Element():
                return obj
            case ET.ElementTree():
                return obj.getroot()
            case datatypes.IsTreeIterator():
                # consume the whole iterator, otherwise the tree is incomplete.
                for _ in obj:  # ty: ignore[not-iterable]  # an iterparse() iterator
                    pass
                return obj.root
        raise TypeError(obj)

    @classmethod
    def supports(cls, instance) -> bool:
        match instance:
            case datatypes.IsTreeIterator() | ET.ElementTree() | ET.Element():
                return True
            case _:
                return False

    def get_parent_node(self, node_or_index: core.ModelIndex | ET.Element):
        # only lxml has Element.getparent()
        # for builtin Elements we need to go through indexes since we do not have a
        # full ElementTree.
        # might be worth having two XML models, a lazy one and a full-featured one.
        # Then we could use xpath to get parent here.
        if isinstance(node_or_index, core.ModelIndex):
            index = node_or_index
        elif indexes := self.search_tree(
            node_or_index, role=self.Roles.NodeRole, max_results=1
        ):
            index = indexes[0]
        else:
            return None
        parent = index.parent()
        return parent.data(self.Roles.NodeRole)


if __name__ == "__main__":
    from prettyqt import widgets

    app = widgets.app()
    xml = """<root>
<element key='value'>text</element>
<element><sub>text</sub></element>
<empty-element xmlns="http://testns/" />
</root>
"""
    xml = ET.parse(io.StringIO(xml))
    table = widgets.TreeView()
    model = XmlModel(xml, parent=table)
    table.setRootIsDecorated(True)
    # table.setSortingEnabled(True)
    table.set_model(model)

    def test(new, old):
        node = new.data(new.model().Roles.NodeRole)
        new.model().get_parent_node(node)

    table.selectionModel().currentChanged.connect(test)
    table.show()
    with app.debug_mode():
        app.exec()
