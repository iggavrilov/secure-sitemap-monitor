"""Optional, authenticated Slack slash-command adapter."""

from secure_sitemap_monitor.slack.app import create_app
from secure_sitemap_monitor.slack.config import SlackConfig

__all__ = ["SlackConfig", "create_app"]
