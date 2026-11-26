import pytest
from django.core.management import CommandError, call_command


class TestNotifierCommand:
    def test_refuses_to_start_without_a_cooldown(self, settings):
        settings.NOTIFY_COOLDOWN_MINUTES = None

        with pytest.raises(CommandError, match="NOTIFY_COOLDOWN_MINUTES"):
            call_command("notifier")
