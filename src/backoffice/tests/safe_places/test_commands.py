from unittest.mock import patch

import pytest
from django.core.management import call_command
from model_bakery import baker

from locations.models import Tag


@pytest.mark.django_db
class TestLearnPlacesCommand:
    def test_every_tag(self):
        tags = baker.make(Tag, _quantity=2)

        with patch(
            "safe_places.management.commands.learn_places.learn_places", return_value=[]
        ) as learn:
            call_command("learn_places")

        assert {call.args[0] for call in learn.call_args_list} == set(tags)

    def test_one_tag(self):
        tag = baker.make(Tag, name="KTM")
        baker.make(Tag, name="Golf")

        with patch(
            "safe_places.management.commands.learn_places.learn_places", return_value=[]
        ) as learn:
            call_command("learn_places", tag="KTM")

        learn.assert_called_once_with(tag)
