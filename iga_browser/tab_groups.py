"""In-memory tab ordering and group membership, independent of browser content.

Tab keys are opaque and must be globally unique among windows. Actual web views,
terminal panes and Tor processes remain owned by their controllers.
"""
from dataclasses import dataclass
from uuid import uuid4


@dataclass(frozen=True)
class Group:
    key: str
    name: str
    colour: str


class TabStrip:
    def __init__(self):
        self.tabs = []
        self.groups = {}
        self.membership = {}

    def add(self, tab, index=None):
        if tab in self.tabs:
            raise ValueError('Tab already belongs to this window')
        index = len(self.tabs) if index is None else max(0, min(index, len(self.tabs)))
        self.tabs.insert(self._outside_group(index), tab)

    def create_group(self, tab, name, colour):
        self._require_tab(tab)
        name = name.strip()
        if not name:
            raise ValueError('A group needs a name')
        group = Group(uuid4().hex, name, colour)
        old = self.membership.pop(tab, None)
        if old is not None:
            original = self.tabs.index(tab)
            self.tabs.remove(tab)
            members = [i for i, item in enumerate(self.tabs) if self.membership.get(item) == old]
            self.tabs.insert(members[-1] + 1 if members else original, tab)
        self.groups[group.key] = group
        self.membership[tab] = group.key
        self._discard_empty(old)
        return group.key

    def _require_tab(self, tab):
        if tab not in self.tabs:
            raise ValueError('Tab is not in this window')

    def _outside_group(self, index):
        if 0 < index < len(self.tabs):
            before = self.membership.get(self.tabs[index - 1])
            if before is not None and before == self.membership.get(self.tabs[index]):
                while index < len(self.tabs) and self.membership.get(self.tabs[index]) == before:
                    index += 1
        return index

    def _discard_empty(self, group):
        if group is not None and group not in self.membership.values():
            self.groups.pop(group, None)

    def assign(self, tab, group):
        self._require_tab(tab)
        if group not in self.groups:
            raise ValueError('Unknown group')
        old = self.membership.get(tab)
        if old == group:
            return
        self.tabs.remove(tab)
        self.membership.pop(tab, None)
        members = [i for i, item in enumerate(self.tabs) if self.membership.get(item) == group]
        index = members[-1] + 1 if members else len(self.tabs)
        self.tabs.insert(index, tab)
        self.membership[tab] = group
        self._discard_empty(old)

    def ungroup(self, tab):
        self._require_tab(tab)
        group = self.membership.pop(tab, None)
        if group is None:
            return
        original = self.tabs.index(tab)
        self.tabs.remove(tab)
        remaining = [i for i, item in enumerate(self.tabs) if self.membership.get(item) == group]
        self.tabs.insert(remaining[-1] + 1 if remaining else original, tab)
        self._discard_empty(group)

    def move(self, tab, index, group=None):
        self._require_tab(tab)
        if group is not None and group not in self.groups:
            raise ValueError('Unknown group')
        old = self.membership.pop(tab, None)
        self.tabs.remove(tab)
        index = max(0, min(index, len(self.tabs)))
        if group is None:
            index = self._outside_group(index)
        else:
            members = [i for i, item in enumerate(self.tabs) if self.membership.get(item) == group]
            if members:
                index = max(members[0], min(index, members[-1] + 1))
            self.membership[tab] = group
        self.tabs.insert(index, tab)
        self._discard_empty(old)

    def remove(self, tab):
        self._require_tab(tab)
        self.tabs.remove(tab)
        group = self.membership.pop(tab, None)
        self._discard_empty(group)

    def transfer_group(self, key, destination, index):
        if destination is self or key not in self.groups:
            raise ValueError('Invalid group transfer')
        group = self.groups[key]
        members = [tab for tab in self.tabs if self.membership.get(tab) == key]
        if key in destination.groups or any(tab in destination.tabs for tab in members):
            raise ValueError('Destination already contains this group or tab')
        index = destination._outside_group(max(0, min(index, len(destination.tabs))))
        for tab in members:
            self.tabs.remove(tab)
            del self.membership[tab]
        del self.groups[key]
        destination.groups[key] = group
        destination.tabs[index:index] = members
        destination.membership.update((tab, key) for tab in members)

    def move_group(self, group, index):
        if group not in self.groups:
            raise ValueError('Unknown group')
        members = [tab for tab in self.tabs if self.membership.get(tab) == group]
        self.tabs[:] = [tab for tab in self.tabs if self.membership.get(tab) != group]
        index = self._outside_group(max(0, min(index, len(self.tabs))))
        self.tabs[index:index] = members

    def transfer_tab(self, tab, destination, index, group=None):
        self._require_tab(tab)
        if destination is self or tab in destination.tabs or type(index) is not int:
            raise ValueError('Invalid tab transfer')
        if group is not None and group not in destination.groups:
            raise ValueError('Unknown destination group')
        self.remove(tab)
        destination.add(tab, index)
        if group is not None:
            destination.move(tab, index, group)

    def rename_group(self, key, name, colour=None):
        group = self.groups.get(key)
        name = name.strip()
        if group is None or not name:
            raise ValueError('Unknown group or empty name')
        self.groups[key] = Group(key, name, group.colour if colour is None else colour)

    def dissolve_group(self, key):
        if key not in self.groups:
            raise ValueError('Unknown group')
        for tab in tuple(self.membership):
            if self.membership[tab] == key:
                del self.membership[tab]
        del self.groups[key]
