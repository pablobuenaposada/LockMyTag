from unittest.mock import patch

import pytest
from django.core.management import call_command
from model_bakery import baker

from locations.models import Tag


@pytest.mark.django_db
class TestLearnPlacesCommand:
    def test_every_enabled_tag(self):
        enabled = baker.make(Tag, places_enabled=True)
        baker.make(Tag, places_enabled=False)

        with patch(
            "places.management.commands.learn_places.learn_places", return_value=[]
        ) as learn:
            call_command("learn_places")

        learn.assert_called_once_with(enabled)

    def test_one_tag_even_if_not_enabled(self):
        tag = baker.make(Tag, name="KTM", places_enabled=False)
        baker.make(Tag, name="Golf", places_enabled=True)

        with patch(
            "places.management.commands.learn_places.learn_places", return_value=[]
        ) as learn:
            call_command("learn_places", tag="KTM")

        learn.assert_called_once_with(tag)
