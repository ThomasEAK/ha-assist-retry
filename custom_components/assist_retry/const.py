"""Constants for Assist Retry."""

DOMAIN = "assist_retry"
CONF_AGENT = "agent"
CONF_RETRIES = "retries"
CONF_FALLBACK_AGENTS = "fallback_agents"
CONF_SWITCH_AFTER = "switch_after"
CONF_SWITCH_HOURS = "switch_hours"
DEFAULT_RETRIES = 1
DEFAULT_SWITCH_AFTER = 2
DEFAULT_SWITCH_HOURS = 0
EVENT_RETRIED = "assist_retry_retried"
EVENT_SWITCHED = "assist_retry_switched"
# Characters of an answer held back before passing them on, so an early failure can still be
# retried unheard. The voice pipeline waits for about 60 characters before it starts speaking.
HOLD_CHARS = 60
