# -*- coding: utf-8 -*-
import logging
import mastodon
import wx
from pubsub import pub

log = logging.getLogger("sessions.mastodon.streaming")

class StreamListener(mastodon.StreamListener):

    def __init__(self, session_name, user_id):
        self.session_name = session_name
        self.user_id = user_id
        self.stopped = False
        super(StreamListener, self).__init__()

    def publish(self, topic, **kwargs):
        # A stopped stream stays connected until the server sends something else.
        if not self.stopped:
            wx.CallAfter(pub.sendMessage, topic, session_name=self.session_name, **kwargs)

    def on_update(self, status):
        self.publish("mastodon.status_received", status=status)

    def on_status_update(self, status):
        self.publish("mastodon.status_updated", status=status)

    def on_conversation(self, conversation):
        self.publish("mastodon.conversation_received", conversation=conversation)

    def on_notification(self, notification):
        self.publish("mastodon.notification_received", notification=notification)

    def on_unknown_event(self, event, payload):
        log.error("Unknown event: {} with payload as {}".format(event, payload))
