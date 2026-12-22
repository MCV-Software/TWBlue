"""Mastodon buffers with real wx list controls, real threads and the real streaming chain.

Only the server, the sounds, the speech and the text of each post are faked."""
import random
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import wx
from mastodon import MastodonNotFoundError
from pubsub import pub

import config
from controller.buffers.mastodon.base import BaseBuffer
from controller.mainController import Controller
from sessions.mastodon.session import Session
from sessions.mastodon.streaming import StreamListener

NAME = "jane@example.test (Mastodon)"
MY_ID = 5


def post(id, author=6, hidden=False):
    return SimpleNamespace(id=id, reblog=None, hidden=hidden, account=SimpleNamespace(id=author),
                           visibility="public", media_attachments=[], created_at="2026-01-01T00:00:00Z")


class Server:
    """Returns the newest posts, newest first, ignoring min_id as the favourites endpoint does."""
    def __init__(self):
        self.posts = []

    def timeline(self, min_id=None, limit=40):
        return list(reversed(self.posts[-limit:]))

    def status_delete(self, id):
        self.posts = [p for p in self.posts if p.id != id]


@pytest.fixture(scope="module")
def app():
    return wx.GetApp() or wx.App()


@pytest.fixture
def world(app, monkeypatch):
    spoken = []
    monkeypatch.setattr("output.speak", lambda text, *args, **kwargs: spoken.append(text))
    monkeypatch.setattr(config, "app", {"app-settings": {"read_long_posts_in_gui": False}}, raising=False)
    monkeypatch.setattr("sessions.mastodon.utils.evaluate_filters",
                        lambda post, current_context: "hide" if post.hidden else None)
    monkeypatch.setattr("sessions.mastodon.templates.render_post", lambda post, *args, **kwargs: str(post.id))
    frame = wx.Frame(None)
    # A running main loop is simulated by processing pending events by hand.
    loop = wx.GUIEventLoop()
    activator = wx.EventLoopActivator(loop)
    server = Server()

    def build(reverse=False, cached=()):
        session = Session.__new__(Session)
        session.db = {"user_id": MY_ID, "utc_offset": 0}
        if cached:
            session.db["home_timeline"] = list(cached)
        session.settings = {"general": {"reverse_timelines": reverse, "persist_size": 100, "max_posts_per_call": 40,
                                        "read_preferences_from_instance": False, "relative_times": False,
                                        "show_screen_names": False},
                            "other_buffers": {"autoread_buffers": [], "muted_buffers": []},
                            "sound": {"session_mute": True, "indicate_audio": False, "indicate_img": False},
                            "templates": {"post": ""}}
        session.api = server
        session.sound = Mock()
        session.get_name = lambda: NAME
        buffer = BaseBuffer(parent=frame, function="timeline", name="home_timeline", sessionObject=session,
                            account=NAME)
        buffer.compose_function = lambda item, *args, **kwargs: [str(item.id), "", "", ""]
        controller = Controller.__new__(Controller)
        controller.buffers = [buffer]
        controller.view = SimpleNamespace(get_current_buffer=lambda: buffer.buffer)
        controller.showing = False
        pub.subscribe(session.on_status, "mastodon.status_received")
        pub.subscribe(controller.mastodon_new_item, "mastodon.new_item")
        return SimpleNamespace(buffer=buffer, controller=controller, session=session, server=server,
                               spoken=spoken, loop=loop, listener=StreamListener(NAME, MY_ID))

    yield build
    pub.unsubAll("mastodon.status_received")
    pub.unsubAll("mastodon.new_item")
    del activator
    frame.Destroy()


def process_events(world):
    wx.GetApp().ProcessPendingEvents()
    while world.loop.Pending():
        world.loop.Dispatch()


def in_background(world, function, *args):
    """Run function in another thread, as timers and streaming do, while the main thread serves it."""
    errors = []

    def run():
        try:
            function(*args)
        except Exception as e:
            errors.append(e)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while thread.is_alive() and time.time() < deadline:
        process_events(world)
        thread.join(0.001)
    process_events(world)
    assert not thread.is_alive(), "deadlock"
    assert not errors, errors


def refresh(world):
    in_background(world, world.buffer.start_stream, True)


def rows(world):
    control = world.buffer.buffer.list.list
    return [int(control.GetItemText(i)) for i in range(control.GetItemCount())]


def data(world):
    return [p.id for p in world.session.db.get("home_timeline", [])]


def assert_synchronized(world):
    assert rows(world) == data(world)


@pytest.mark.parametrize("reverse", [False, True])
def test_refresh_which_returns_already_loaded_posts(world, reverse):
    """Seen in a real log: favourites had 40 rows, one new post arrived and the list ended with 80."""
    w = world(reverse)
    w.server.posts = [post(i) for i in range(1, 41)]
    refresh(w)
    w.server.posts.append(post(41))
    refresh(w)
    assert len(rows(w)) == 41
    assert_synchronized(w)


@pytest.mark.parametrize("reverse", [False, True])
def test_startup_with_cached_posts(world, reverse):
    w = world(reverse, cached=[post(1), post(2)])
    w.server.posts = [post(1), post(2), post(3)]
    refresh(w)
    assert sorted(rows(w)) == [1, 2, 3]
    assert_synchronized(w)


@pytest.mark.parametrize("reverse", [False, True])
def test_streamed_posts_arrive_through_the_main_thread(world, reverse):
    w = world(reverse)
    w.server.posts = [post(1)]
    refresh(w)
    for new in (post(2), post(2), post(3, hidden=True), post(4)):
        in_background(w, w.listener.on_update, new)
    assert sorted(rows(w)) == [1, 2, 4]
    assert_synchronized(w)


@pytest.mark.parametrize("reverse", [False, True])
def test_deleting_own_post_while_another_arrives(world, monkeypatch, reverse):
    w = world(reverse)
    w.server.posts = [post(1), post(2, author=MY_ID), post(3)]
    refresh(w)
    w.buffer.buffer.list.select_item(rows(w).index(2))

    def confirm():
        in_background(w, w.listener.on_update, post(4))
        return True

    monkeypatch.setattr("controller.buffers.mastodon.base.mastodon_dialogs.delete_post_dialog", confirm)
    w.buffer.destroy_status()
    assert sorted(rows(w)) == [1, 3, 4]
    assert_synchronized(w)


@pytest.mark.parametrize("reverse", [False, True])
def test_invisible_interface_reads_every_post(world, reverse):
    w = world(reverse)
    w.server.posts = [post(i) for i in range(1, 11)]
    refresh(w)
    refresh(w)
    del w.spoken[:]
    w.controller.go_home()
    for _unused in range(len(rows(w)) + 2):
        w.controller.down()
    heard = {text for text in w.spoken if text is not None}
    assert heard == {str(id) for id in data(w)}
    w.controller.go_end()
    assert w.spoken[-1] == str(data(w)[-1])


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("seed", range(5))
def test_random_mix_of_refreshes_streaming_and_deletions(world, monkeypatch, reverse, seed):
    chance = random.Random(seed)
    w = world(reverse)
    monkeypatch.setattr("controller.buffers.mastodon.base.mastodon_dialogs.delete_post_dialog", lambda: True)
    next_id = 1
    for step in range(150):
        operation = chance.choice(["publish", "refresh", "stream", "repeat", "delete"])
        new = post(next_id, author=MY_ID, hidden=chance.random() < 0.2)
        next_id += 1
        if operation == "publish":
            w.server.posts.append(new)
        elif operation == "refresh":
            refresh(w)
        elif operation == "stream":
            w.server.posts.append(new)
            in_background(w, w.listener.on_update, new)
        elif operation == "repeat" and w.server.posts:
            in_background(w, w.listener.on_update, chance.choice(w.server.posts))
        elif operation == "delete" and rows(w):
            w.buffer.buffer.list.select_item(chance.randrange(len(rows(w))))
            w.buffer.destroy_status()
        assert rows(w) == data(w), "step %d, %s" % (step, operation)
        assert len(set(rows(w))) == len(rows(w))


def test_buffer_closed_while_its_posts_are_loading(world):
    """Seen in a real log: a conversation was closed while the periodic update was still going."""
    w = world()
    w.server.posts = [post(1)]
    fetch = w.server.timeline

    def close_and_fetch(**kwargs):
        wx.CallAfter(w.buffer.buffer.Destroy)
        return fetch(**kwargs)

    w.server.timeline = close_and_fetch
    w.buffer.function = "timeline"
    refresh(w)
    assert w.buffer.is_destroyed()
    assert data(w) == []
    in_background(w, w.listener.on_update, post(2))


def test_closed_buffers_are_not_updated():
    controller = Controller.__new__(Controller)
    session = SimpleNamespace(is_logged=True)
    closed = Mock(session=session)
    first = Mock(session=session)
    first.start_stream.side_effect = lambda **kwargs: controller.buffers.remove(closed)
    controller.buffers = [first, closed]
    controller.update_buffers()
    closed.start_stream.assert_not_called()


def test_deleting_a_post_already_deleted_elsewhere(world, monkeypatch):
    w = world()
    w.server.posts = [post(1), post(2, author=MY_ID)]
    refresh(w)
    w.buffer.buffer.list.select_item(rows(w).index(2))
    monkeypatch.setattr("controller.buffers.mastodon.base.mastodon_dialogs.delete_post_dialog", lambda: True)
    w.server.status_delete = Mock(side_effect=MastodonNotFoundError)
    w.buffer.destroy_status()
    assert rows(w) == [1]
    assert_synchronized(w)
    w.session.sound.play.assert_not_called()
