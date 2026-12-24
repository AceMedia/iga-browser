"""Extension actions for the context menu of regular web pages."""

from fnmatch import fnmatchcase


def checked(options):
    """An extension's menu item, refused unless every field IGA reads has the type it expects. The menu is built
    from these later, on a right click, where a wrong type would be an error in the browser itself."""
    if not isinstance(options, dict):
        raise ValueError("Invalid extension menu item.")
    for field, kind in (("title", str), ("type", str), ("enabled", bool), ("visible", bool)):
        if field in options and not isinstance(options[field], kind):
            raise ValueError("Invalid extension menu item.")
    for field in ("contexts", "documentUrlPatterns"):
        values = options.get(field, [])
        if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
            raise ValueError("Invalid extension menu item.")
    if "parentId" in options and not isinstance(options["parentId"], (str, int)):
        raise ValueError("Invalid extension menu item.")
    return dict(options)


# Chrome has no stated limit; these keep one extension from making the menu too large or too deep to build.
MOST_ITEMS = 200
DEEPEST = 8


class ExtensionContextMenus:
    def __init__(self, dispatch, enabled):
        self.dispatch = dispatch
        self.enabled = enabled
        self.items = {}

    def run(self, method, args, extension, name):
        entries = self.items.setdefault(extension, {})
        if method == "contextMenus.removeAll":
            entries.clear()
            return None
        if method == "contextMenus.create":
            if len(args) != 1:
                raise ValueError("Invalid extension menu item.")
            options = checked(args[0])
            key = options.get("id")
            if isinstance(key, bool) or not isinstance(key, (str, int)) or key in entries:
                raise ValueError("Each extension menu item needs a unique ID.")
            if len(entries) >= MOST_ITEMS:
                raise ValueError("This extension has too many menu items.")
            entries[key] = (name, options)
            return None
        key = args[0] if args else None
        if isinstance(key, bool) or not isinstance(key, (str, int)) or key not in entries:
            raise ValueError("The extension menu item does not exist.")
        if method == "contextMenus.update":
            if len(args) != 2 or not isinstance(args[1], dict) or "id" in args[1]:
                raise ValueError("Invalid extension menu item.")
            entries[key] = (entries[key][0], checked(dict(entries[key][1], **args[1])))
        elif method == "contextMenus.remove":
            del entries[key]
        else:
            raise ValueError("Unsupported extension menu request.")
        return None

    def append(self, menu, tab):
        url = tab.get("url", "")
        if not url.startswith(("https://", "http://")):
            return
        for extension, entries in self.items.items():
            if not self.enabled(extension):
                continue
            visible = {}
            for key, (name, options) in entries.items():
                if not options.get("visible", True):
                    continue
                contexts = options.get("contexts", ["page"])
                if not any(context in contexts for context in ("all", "page")):
                    continue
                patterns = options.get("documentUrlPatterns", ["<all_urls>"])
                if any(pattern == "<all_urls>" or fnmatchcase(url, pattern) for pattern in patterns):
                    visible[key] = (name, options)
            if not visible:
                continue
            group = menu.addMenu(next(iter(visible.values()))[0])
            self.append_children(group, extension, visible, tab, parent=None, seen=set(), depth=1)
            group.menuAction().setVisible(bool(group.actions()))

    def append_children(self, menu, extension, visible, tab, parent, seen, depth):
        for key, (_, options) in visible.items():
            if options.get("parentId") != parent or key in seen:
                continue
            title = options.get("title", "")
            kind = options.get("type", "normal")
            if kind == "separator":
                menu.addSeparator()
                continue
            if not isinstance(title, str) or not title:
                continue
            if any(item.get("parentId") == key for _, item in visible.values()):
                if depth >= DEEPEST:
                    continue  # Deeper than any real menu: left out.
                child = menu.addMenu(title[:120])
                child.setEnabled(options.get("enabled", True))
                self.append_children(child, extension, visible, tab, key, seen | {key}, depth + 1)
                continue
            action = menu.addAction(title[:120])
            action.setEnabled(options.get("enabled", True))
            details = {field: value for field, value in tab.items() if field != "url"}
            action.triggered.connect(lambda _, key=key: self.dispatch(
                extension, "contextMenus.onClicked", {"menuItemId": key, "pageUrl": tab["url"]}, details,
            ))
