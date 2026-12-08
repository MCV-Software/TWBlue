from types import SimpleNamespace
from unittest.mock import Mock

import builtins

import pytest

# Modules below translate strings at import time.
if not hasattr(builtins, "_"):
    builtins._ = lambda text: text

from controller.buffers.mastodon.base import BaseBuffer
from controller.buffers.mastodon.notifications import NotificationsBuffer
from controller.mastodon.handler import Handler


def make_buffer(buffer_class, selected, items):
    buffer = buffer_class.__new__(buffer_class)
    buffer.name = "home_timeline"
    buffer.session = SimpleNamespace(db={"home_timeline": items}, settings={"general": {"relative_times": True}})
    buffer.buffer = Mock()
    buffer.buffer.list.get_selected.return_value = selected
    return buffer


@pytest.mark.parametrize("selected,items", [(-1, ["post"]), (0, []), (1, ["post"])])
def test_get_item_without_item_at_selection(selected, items):
    assert make_buffer(BaseBuffer, selected, items).get_item() is None


def test_get_item_returns_selected_item():
    assert make_buffer(BaseBuffer, 1, ["first", "second"]).get_item() == "second"


@pytest.mark.parametrize("buffer_class", [BaseBuffer, NotificationsBuffer])
def test_focus_without_item_does_nothing(buffer_class):
    buffer = make_buffer(buffer_class, 0, [])
    buffer.onFocus()
    buffer.buffer.list.list.SetItem.assert_not_called()


def test_open_timeline_without_item_does_nothing():
    buffer = Mock(spec=["get_item", "type"])
    buffer.get_item.return_value = None
    buffer.type = "baseBuffer"
    assert Handler.open_timeline(None, controller=Mock(), buffer=buffer) is None


def test_timeline_without_posts_takes_username_from_account():
    buffer = BaseBuffer.__new__(BaseBuffer)
    buffer.name = "12-timeline"
    buffer.type = "baseBuffer"
    buffer.function = "account_statuses"
    buffer.args, buffer.kwargs = (), {"id": 12}
    buffer.account = "me"
    buffer.execution_time = 0
    buffer.finished_timeline = False
    buffer.sound = None
    buffer.session = Mock()
    buffer.session.db = {"12-timeline": []}
    buffer.session.settings = {"general": {"max_posts_per_call": 40, "reverse_timelines": False},
                               "other_buffers": {"autoread_buffers": []}}
    buffer.session.api.account_statuses.return_value = []
    buffer.session.api.account.return_value = SimpleNamespace(username="someone")
    buffer.session.order_buffer.return_value = 0
    buffer.put_items_on_list = Mock()
    assert buffer.start_stream(mandatory=True) == 0
    assert buffer.username == "someone"
    buffer.session.api.account.assert_called_once_with(id=12)
