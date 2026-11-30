from ripple.gateways.exceptions import TooManyRequests

import logging
import time

log = logging.getLogger(__name__)

class GatewayUtils:
    _MIN_BACKOFF_TIME_SECS = 0.1
    _MAX_BACKOFF_TIME_SECS = 2.0

    def __init__(self):
        self._backoff_time_secs = 0.1

    def backoff_request(self, request, *args, **kw):
        """For any remote request, call it normally. While it throws a TooManyRequests exception, backoff exponentially until reaching _MAX_BACKOFF_TIME_SECS, failing requests that got TooManyRequests. For requests that succeed, the backoff time is halved until it reaches a minimum of _MIN_BACKOFF_TIME_SECS."""
        response = None
        try:
            response = request(*args, **kw)
            self._backoff_time_secs = max(self._MIN_BACKOFF_TIME_SECS, self._backoff_time_secs / 2)
        except TooManyRequests as e:
            log.error(e)
            time.sleep(self._backoff_time_secs)
            self._backoff_time_secs *= min(self._MAX_BACKOFF_TIME_SECS, 2*self._backoff_time_secs)
        return response