from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from controller.buffers.mastodon.announcements import AnnouncementsBuffer
from controller.buffers.mastodon.base import BaseBuffer
from controller.buffers.mastodon.community import CommunityBuffer
from controller.buffers.mastodon.conversations import ConversationBuffer, ConversationListBuffer
from controller.buffers.mastodon.mentions import MentionsBuffer
from controller.buffers.mastodon.notifications import NotificationsBuffer
from controller.buffers.mastodon.search import SearchBuffer
from controller.buffers.mastodon.users import UserBuffer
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
    buffer.buffer = Mock()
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


ACTIONS = ["reply", "send_message", "share_item", "quote", "audio", "url", "destroy_status", "edit_status",
           "pin_status", "open_in_browser", "add_to_favorites", "remove_from_favorites", "toggle_favorite",
           "toggle_bookmark", "mute_conversation", "view_item", "ocr_image", "vote", "get_item_url",
           "get_message", "get_formatted_message", "can_share", "onFocus", "show_menu", "get_more_items"]

BUFFERS = [BaseBuffer, NotificationsBuffer, MentionsBuffer, UserBuffer, ConversationListBuffer,
           ConversationBuffer, CommunityBuffer, SearchBuffer, AnnouncementsBuffer]


@pytest.mark.parametrize("buffer_class", BUFFERS)
@pytest.mark.parametrize("action", ACTIONS)
def test_no_action_fails_without_item(buffer_class, action, monkeypatch):
    monkeypatch.setattr("output.speak", Mock())
    monkeypatch.setattr("sound.URLPlayer", Mock(**{"player.is_playing.return_value": False}), raising=False)
    monkeypatch.setattr("config.app", {"app-settings": {"read_long_posts_in_gui": False}})
    buffer = make_buffer(buffer_class, -1, [])
    buffer.buffer.list.get_count.return_value = 0
    buffer.session.db["pagination_info"] = {}
    # The context menu receives the wx event which opened it.
    getattr(buffer, action)(*([None] if action == "show_menu" else []))
