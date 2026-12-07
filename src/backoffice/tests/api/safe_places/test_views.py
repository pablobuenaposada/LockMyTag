import base64

import pytest
from django.contrib.auth import get_user_model
from django.shortcuts import resolve_url
from faker import Faker
from model_bakery import baker
from rest_framework import status

from api.safe_places.serializers import SafePlaceSerializer
from locations.models import Tag
from safe_places.models import SafePlace

User = get_user_model()
PASSWORD = "password"


def auth(username):
    token = base64.b64encode(f"{username}:{PASSWORD}".encode()).decode()
    return {"HTTP_AUTHORIZATION": f"Basic {token}"}


def safe_place(tag, latitude, **fields):
    # Far enough apart that they never overlap
    return baker.make(
        SafePlace, tag=tag, latitude=latitude, longitude=2.0, radius=100, **fields
    )


@pytest.mark.django_db
class TestsSafePlaceListByTagView:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.tag = baker.make(Tag)
        User.objects.create_superuser(username="owner", password=PASSWORD)
        User.objects.create_user(username="guest", password=PASSWORD)

    def test_url(self):
        assert (
            resolve_url("api:safe-places-by-tag", self.tag.id)
            == f"/api/safe-places/{self.tag.id}"
        )

    def test_missing_authentication(self, client):
        response = client.get(resolve_url("api:safe-places-by-tag", self.tag.id))

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_success_most_time_spent_first(self, client):
        quiet = safe_place(self.tag, 41.0, hours_spent=3)
        home = safe_place(self.tag, 41.1, hours_spent=300)
        safe_place(baker.make(Tag), 41.0)  # another tag's

        response = client.get(
            resolve_url("api:safe-places-by-tag", self.tag.id), **auth("owner")
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.data == SafePlaceSerializer([home, quiet], many=True).data

    def test_not_found(self, client):
        response = client.get(
            resolve_url("api:safe-places-by-tag", Faker().uuid4()), **auth("owner")
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_a_tag_not_shared_with_the_viewer(self, client):
        safe_place(self.tag, 41.0)

        response = client.get(
            resolve_url("api:safe-places-by-tag", self.tag.id), **auth("guest")
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_a_tag_shared_with_the_viewer(self, client):
        self.tag.viewers.add(User.objects.get(username="guest"))
        place = safe_place(self.tag, 41.0)

        response = client.get(
            resolve_url("api:safe-places-by-tag", self.tag.id), **auth("guest")
        )

        assert response.data == SafePlaceSerializer([place], many=True).data
