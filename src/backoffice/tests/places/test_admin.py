from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.contrib.admin.sites import AdminSite
from model_bakery import baker

from locations.admin import TagAdmin
from locations.models import Tag


@pytest.mark.django_db
class TestTagAdminLearnsOnEnable:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.admin = TagAdmin(Tag, AdminSite())

    def save(self, tag, changed):
        form = SimpleNamespace(changed_data=changed)
        with patch("locations.admin.learn_places") as learn:
            self.admin.save_model(None, tag, form, change=True)
        return learn

    def test_turning_it_on_learns_straight_away(self):
        tag = baker.make(Tag, places_enabled=True)

        self.save(tag, ["places_enabled"]).assert_called_once_with(tag)

    def test_turning_it_off_does_not(self):
        tag = baker.make(Tag, places_enabled=False)

        self.save(tag, ["places_enabled"]).assert_not_called()

    def test_editing_something_else_does_not(self):
        tag = baker.make(Tag, places_enabled=True)

        self.save(tag, ["name"]).assert_not_called()
