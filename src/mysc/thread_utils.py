# -*- coding: utf-8 -*-
import logging
log = logging.getLogger("mysc.thread_utils")
import threading
import wx
from pubsub import pub

def call_in_main_thread(func, *args, **kwargs):
    """Run func in the wx main thread, wait for it and return its result.

    Buffer data and their list controls must change together, so only one thread may modify them."""
    if wx.GetApp() is None or wx.IsMainThread():
        return func(*args, **kwargs)
    finished = threading.Event()
    outcome = {}
    def run():
        try:
            outcome["result"] = func(*args, **kwargs)
        except Exception as e:
            outcome["error"] = e
        finally:
            finished.set()
    wx.CallAfter(run)
    finished.wait()
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("result")

def call_threaded(func, *args, **kwargs):
    #Call the given function in a daemonized thread and return the thread.
    def new_func(*a, **k):
        try:
            func(*a, **k)
        except:
            log.exception("Thread %d with function %r, args of %r, and kwargs of %r failed to run." % (threading.current_thread().ident, func, a, k))
#   pass
    thread = threading.Thread(target=new_func, args=args, kwargs=kwargs)
    thread.daemon = True
    thread.start()
    return thread
