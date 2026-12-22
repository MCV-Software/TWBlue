"""Stopping Mastodon streams must not keep the program waiting, for instance when closing it."""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests
from mastodon.streaming import SSEStreamHandle

from sessions.mastodon.session import Session
from sessions.mastodon.streaming import StreamListener

HEARTBEAT = 3


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self.send_response(200)
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            while True:
                self.wfile.write(b"8\r\n:thump\n\n\r\n")
                self.wfile.flush()
                time.sleep(HEARTBEAT)
        except OSError:
            pass

    def log_message(self, *args):
        pass


@pytest.fixture
def url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/" % server.server_port
    server.shutdown()


def test_stopping_streams_does_not_wait_for_the_server(url):
    def connect():
        return requests.get(url, stream=True, timeout=30)

    listener = StreamListener("me", 1)
    streams = [SSEStreamHandle(connect(), connect, True, 30, listener)._start() for _unused in range(2)]
    session = Session.__new__(Session)
    session._stream_lock = threading.Lock()
    session.user_stream, session.direct_stream = streams
    session.get_name = lambda: "me"
    time.sleep(0.5)
    start = time.time()
    session.stop_streaming()
    assert time.time() - start < 1
    assert listener.stopped
    assert session.user_stream is None and session.direct_stream is None
    for stream in streams:
        stream.join(HEARTBEAT * 3)
        assert not stream.is_alive()


def test_stopped_listener_publishes_nothing(monkeypatch):
    published = []
    monkeypatch.setattr("wx.CallAfter", lambda *args, **kwargs: published.append(args))
    listener = StreamListener("me", 1)
    listener.stopped = True
    listener.on_update(object())
    listener.on_notification(object())
    assert published == []
