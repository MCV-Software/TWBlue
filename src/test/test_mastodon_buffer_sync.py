"""The list control of a buffer must always hold the same items, in the same order, as session.db."""
import copy
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from controller.buffers.mastodon.base import BaseBuffer
from mysc import thread_utils
from sessions.mastodon.session import Session


class ListControl:
    def __init__(self):
        self.rows = []

    def get_count(self):
        return len(self.rows)

    def get_selected(self):
        return 0 if self.rows else -1

    def insert_item(self, position, *item):
        if position is True:
            position = 0
        elif position is False:
            position = len(self.rows)
        self.rows.insert(position, item[0])

    def remove_item(self, position):
        self.rows.pop(position)


class CopyingDatabase(dict):
    """Behaves as the database read from disk: every read returns a copy."""
    def __getitem__(self, key):
        return copy.deepcopy(super().__getitem__(key))

    def get(self, key, default=None):
        return self[key] if key in self else default


def post(id, **fields):
    return SimpleNamespace(id=id, reblog=None, **fields)


def make_buffer(reverse=False, db=None, name="home_timeline"):
    session = Session.__new__(Session)
    session.db = {} if db is None else db
    session.settings = {"general": {"reverse_timelines": reverse, "persist_size": 100, "max_posts_per_call": 40,
                                    "read_preferences_from_instance": False, "relative_times": False,
                                    "show_screen_names": False},
                        "other_buffers": {"autoread_buffers": [], "muted_buffers": []},
                        "sound": {"session_mute": False}}
    session.api = Mock()
    buffer = BaseBuffer.__new__(BaseBuffer)
    buffer.name, buffer.type, buffer.account = name, "baseBuffer", "me"
    buffer.function, buffer.args, buffer.kwargs = "timeline", (), {}
    buffer.execution_time, buffer.sound = 0, None
    buffer.session = session
    buffer.compose_function = lambda item, *args, **kwargs: [item.id]
    buffer.buffer = SimpleNamespace(list=ListControl(), set_position=lambda reverse: None)
    return buffer


def receive(buffer, *items):
    buffer.session.api.timeline.return_value = list(reversed(items))
    buffer.start_stream(mandatory=True)


def assert_synchronized(buffer):
    assert buffer.buffer.list.rows == [item.id for item in buffer.session.db[buffer.name]]


@pytest.fixture(autouse=True)
def no_filters(monkeypatch):
    monkeypatch.setattr("sessions.mastodon.utils.evaluate_filters",
                        lambda post, current_context: "hide" if getattr(post, "hidden", False) else None)


@pytest.mark.parametrize("reverse", [False, True])
def test_discarded_items_do_not_reach_the_list(reverse):
    buffer = make_buffer(reverse)
    receive(buffer, post(1), post(2))
    receive(buffer, post(2), post(3), post(4, hidden=True), post(5))
    assert_synchronized(buffer)
    assert sorted(buffer.buffer.list.rows) == [1, 2, 3, 5]


def test_streamed_item_which_is_not_in_the_data_is_ignored():
    buffer = make_buffer()
    receive(buffer, post(1))
    buffer.add_new_item(post(9))
    assert_synchronized(buffer)


def test_streamed_item_loads_a_list_which_was_never_filled():
    buffer = make_buffer(db={"home_timeline": [post(1), post(2)]})
    buffer.session.order_buffer(buffer.name, [post(3)])
    buffer.add_new_item(post(3))
    assert_synchronized(buffer)


@pytest.mark.parametrize("database", [dict, CopyingDatabase])
def test_removing_by_id_changes_data_and_list(database):
    buffer = make_buffer(db=database())
    receive(buffer, post(1, conversation_id=7), post(2, conversation_id=8), post(3, conversation_id=7))
    assert buffer.remove_item_by_id(2)
    assert not buffer.remove_item_by_id(2)
    assert_synchronized(buffer)
    assert buffer.buffer.list.rows == [1, 3]


def test_deleting_a_post_removes_that_post_even_if_positions_change(monkeypatch):
    buffer = make_buffer(reverse=True)
    buffer.session.db["user_id"] = 5
    mine = post(1, account=SimpleNamespace(id=5))
    receive(buffer, mine)

    def confirm():
        receive(buffer, post(2, account=SimpleNamespace(id=6)))
        return True

    monkeypatch.setattr("controller.buffers.mastodon.base.mastodon_dialogs.delete_post_dialog", confirm)
    buffer.destroy_status()
    buffer.session.api.status_delete.assert_called_once_with(id=1)
    assert_synchronized(buffer)
    assert buffer.buffer.list.rows == [2]


def test_work_from_other_threads_runs_in_the_main_thread(monkeypatch):
    pending = []
    queued = threading.Event()
    monkeypatch.setattr(thread_utils.wx, "GetApp", lambda: object())
    monkeypatch.setattr(thread_utils.wx, "IsMainThread", lambda: False)
    monkeypatch.setattr(thread_utils.wx, "CallAfter", lambda func: (pending.append(func), queued.set()))
    result = []
    worker = threading.Thread(target=lambda: result.append(thread_utils.call_in_main_thread(threading.get_ident)))
    worker.start()
    assert queued.wait(5)
    pending[0]()
    worker.join(5)
    assert result == [threading.get_ident()]


@pytest.mark.parametrize("database", [dict, CopyingDatabase])
def test_muting_a_conversation_removes_its_posts(database):
    buffer = make_buffer(db=database())
    receive(buffer, post(1, conversation_id=7), post(2, conversation_id=8), post(3, conversation_id=7))
    buffer.session.get_name = lambda: "me"
    buffer.on_mute_cleanup(conversation_id=7, session_name="me")
    assert_synchronized(buffer)
    assert buffer.buffer.list.rows == [2]
