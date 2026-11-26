import base64

import pytest
from django.contrib.auth import get_user_model
from django.shortcuts import resolve_url
from faker import Faker
from model_bakery import baker
from rest_framework import status

from api.places.serializers import PlaceSerializer
from locations.models import Tag
from places.models import Place

User = get_user_model()
PASSWORD = "password"


def auth(username):
    token = base64.b64encode(f"{username}:{PASSWORD}".encode()).decode()
    return {"HTTP_AUTHORIZATION": f"Basic {token}"}


@pytest.mark.django_db
class TestsPlaceListByTagView:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.tag = baker.make(Tag)
        User.objects.create_superuser(username="owner", password=PASSWORD)
        User.objects.create_user(username="guest", password=PASSWORD)

    def test_url(self):
        assert (
            resolve_url("api:places-by-tag", self.tag.id)
            == f"/api/places/{self.tag.id}"
        )

    def test_missing_authentication(self, client):
        response = client.get(resolve_url("api:places-by-tag", self.tag.id))

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_success_most_time_spent_first(self, client):
        quiet = baker.make(Place, tag=self.tag, hours_spent=3)
        home = baker.make(Place, tag=self.tag, hours_spent=300)
        baker.make(Place)  # another tag's

        response = client.get(
            resolve_url("api:places-by-tag", self.tag.id), **auth("owner")
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.data == PlaceSerializer([home, quiet], many=True).data

    def test_not_found(self, client):
        response = client.get(
            resolve_url("api:places-by-tag", Faker().uuid4()), **auth("owner")
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_a_tag_not_shared_with_the_viewer(self, client):
        baker.make(Place, tag=self.tag)

        response = client.get(
            resolve_url("api:places-by-tag", self.tag.id), **auth("guest")
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND
