import io
import logging

from lxml import etree  # ty: ignore[missing-module-member]  # compiled, no stubs

from prettyqt import core, itemmodels


logger = logging.getLogger(__name__)


def _parse_str(text: str):
    # lxml refuses str input with an encoding declaration: parse the UTF-8 bytes and
    # make the parser ignore the declared encoding.
    return etree.XML(text.encode(), etree.XMLParser(encoding="utf-8"))


def _iterparse_root(context):
    """Return the first element of an iterparse context, after parsing everything.

    Abandoning the iterator would leave the rest of the document unparsed.
    """
    _, root = next(context)
    for _ in context:
        pass
    return root


class LxmlModel(itemmodels.BaseXmlModel):
    """DOM xml model based on lxml. Parses full xml.

    Covers more features than the lazy models. (modifying the tree, xpath, ..)
    """

    SUPPORTS = bytes | str | etree.ElementTree

    def __init__(
        self,
        obj: str | bytes | etree.ElementTree,
        **kwargs,
    ):
        match obj:
            case bytes():
                xml_str = etree.XML(obj)
                tree = etree.ElementTree(xml_str)
            case str():
                tree = etree.ElementTree(_parse_str(obj))
            case etree.ElementTree():
                tree = obj
            case _:
                raise TypeError(obj)
        self.tree = tree
        super().__init__(obj=self.tree.getroot(), **kwargs)

    @classmethod
    def supports(cls, instance) -> bool:
        match instance:
            case etree.ElementTree():
                return True
            case _:
                return False

    def get_parent_node(self, node_or_index: core.ModelIndex | etree.Element):
        if not isinstance(node_or_index, core.ModelIndex):
            return node_or_index.getparent()
        index = node_or_index
        parent = index.parent()
        return parent.data(self.Roles.NodeRole)

    @staticmethod
    def get_key_for_element(element: etree.Element) -> list[int]:
        child_elem = element
        key = []
        while (parent_elem := child_elem.getparent()) is not None:
            key.append(parent_elem.index(child_elem))
            child_elem = parent_elem
        key.reverse()
        return key

    def get_indexes_from_xpath(self, xpath: str) -> list[core.ModelIndex]:
        """Return the indexes of the elements an XPath expression selects.

        Unfetched nodes on the way are fetched; non-element results (attributes,
        strings, numbers) are skipped.
        """
        result = self.tree.xpath(xpath)
        elements = result if isinstance(result, list) else []
        return [
            self._index_for_key(self.get_key_for_element(element))
            for element in elements
            if etree.iselement(element)
        ]

    def _index_for_key(self, key: list[int]) -> core.ModelIndex:
        # the key starts below the root element, which is a row itself if visible.
        index = self.index(0, 0) if self.show_root else core.ModelIndex()
        for row in key:
            if self.canFetchMore(index):
                self.fetchMore(index)
            index = self.index(row, 0, index)
        return index


class LazyLxmlModel(itemmodels.BaseXmlModel):
    """Semi-lazy xml model based on lxml. Fetches all direct child nodes when needed.

    Model cant be modified, that only really makes sense for a full DOM implementation.
    """

    SUPPORTS = io.BytesIO | bytes | str | etree.iterparse | etree.Element

    def __init__(
        self,
        obj: str | bytes | io.BytesIO | etree.ElementTree,
        tag: str | None = None,
        **kwargs,
    ):
        match obj:
            case io.BytesIO():
                context = etree.iterparse(obj, events=("start",), tag=tag)
                root = _iterparse_root(context)
            case bytes():
                context = etree.iterparse(io.BytesIO(obj), events=("start",), tag=tag)
                root = _iterparse_root(context)
            case str():
                context = etree.iterparse(
                    io.BytesIO(obj.encode()), events=("start",), tag=tag, encoding="utf-8"
                )
                root = _iterparse_root(context)
            case etree.iterparse():
                root = _iterparse_root(obj)
            case etree.Element():
                root = obj
            case _:
                raise TypeError(obj)
        super().__init__(obj=root, **kwargs)

    @classmethod
    def supports(cls, instance) -> bool:
        match instance:
            case etree.Element() | etree.iterparse():
                return True
            case _:
                return False

    def get_parent_node(self, node_or_index: core.ModelIndex | etree.Element):
        if not isinstance(node_or_index, core.ModelIndex):
            return node_or_index.getparent()
        index = node_or_index
        parent = index.parent()
        return parent.data(self.Roles.NodeRole)

    @staticmethod
    def get_key_for_element(element: etree.Element) -> list[int]:
        child_elem = element
        key = []
        while (parent_elem := child_elem.getparent()) is not None:
            key.append(parent_elem.index(child_elem))
            child_elem = parent_elem
        key.reverse()
        return key


if __name__ == "__main__":
    from prettyqt import widgets

    app = widgets.app()
    xml = """<root>
<element key='value'>text</element>
<element><sub>text</sub></element>
<empty-element xmlns="http://testns/" />
</root>
"""
    table = widgets.TreeView()
    model = LxmlModel(xml, parent=table)
    table.setRootIsDecorated(True)
    # table.setSortingEnabled(True)
    table.set_model(model)

    def test(new, old):
        node = new.data(new.model().Roles.NodeRole)
        new.model().get_parent_node(node)

    table.selectionModel().currentChanged.connect(test)
    print(model.get_indexes_from_xpath("element"))
    table.show()
    with app.debug_mode():
        app.exec()
