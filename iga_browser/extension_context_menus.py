"""Extension actions for the context menu of regular web pages."""

from fnmatch import fnmatchcase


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
            options, = args
            key = options.get("id")
            if not isinstance(key, (str, int)) or key in entries:
                raise ValueError("Each extension menu item needs a unique ID.")
            entries[key] = (name, dict(options))
            return None
        key = args[0]
        if key not in entries:
            raise ValueError("The extension menu item does not exist.")
        if method == "contextMenus.update":
            entries[key][1].update(args[1])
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
            self.append_children(group, extension, visible, tab, parent=None, seen=set())
            group.menuAction().setVisible(bool(group.actions()))

    def append_children(self, menu, extension, visible, tab, parent, seen):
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
                child = menu.addMenu(title[:120])
                child.setEnabled(options.get("enabled", True))
                self.append_children(child, extension, visible, tab, key, seen | {key})
                continue
            action = menu.addAction(title[:120])
            action.setEnabled(options.get("enabled", True))
            details = {field: value for field, value in tab.items() if field != "url"}
            action.triggered.connect(lambda _, key=key: self.dispatch(
                extension, "contextMenus.onClicked", {"menuItemId": key, "pageUrl": tab["url"]}, details,
            ))
