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


@pytest.mark.django_db
class TestsSafePlaceUpdateView:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.tag = baker.make(Tag)
        self.place = safe_place(self.tag, 41.0, active=False, label="Home")
        User.objects.create_superuser(username="owner", password=PASSWORD)
        guest = User.objects.create_user(username="guest", password=PASSWORD)
        self.tag.viewers.add(guest)
        User.objects.create_user(username="stranger", password=PASSWORD)
        self.url = resolve_url("api:safe-place", self.place.pk)

    def patch(self, client, data, username="owner"):
        return client.patch(
            self.url, data, content_type="application/json", **auth(username)
        )

    def test_url(self):
        assert self.url == f"/api/safe-places/place/{self.place.pk}"

    def test_missing_authentication(self, client):
        response = client.patch(
            self.url, {"active": True}, content_type="application/json"
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_ticking(self, client):
        response = self.patch(client, {"active": True})

        assert response.status_code == status.HTTP_200_OK
        assert response.data == {"id": self.place.pk, "active": True}
        self.place.refresh_from_db()
        assert self.place.active

    def test_unticking_again(self, client):
        self.patch(client, {"active": True})

        self.patch(client, {"active": False})

        self.place.refresh_from_db()
        assert not self.place.active

    def test_nothing_else_can_be_changed(self, client):
        response = self.patch(
            client, {"active": True, "label": "Not home", "radius": 5000}
        )

        assert response.status_code == status.HTTP_200_OK
        self.place.refresh_from_db()
        assert (self.place.label, self.place.radius) == ("Home", 100)

    def test_active_is_required(self, client):
        response = self.patch(client, {})

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        self.place.refresh_from_db()
        assert not self.place.active

    def test_someone_the_tag_is_shared_with_can(self, client):
        response = self.patch(client, {"active": True}, username="guest")

        assert response.status_code == status.HTTP_200_OK
        self.place.refresh_from_db()
        assert self.place.active

    def test_someone_who_cannot_see_the_tag_cannot(self, client):
        response = self.patch(client, {"active": True}, username="stranger")

        # Not found rather than forbidden, so it does not give away the place
        assert response.status_code == status.HTTP_404_NOT_FOUND
        self.place.refresh_from_db()
        assert not self.place.active

    def test_an_unknown_place(self, client):
        self.url = resolve_url("api:safe-place", self.place.pk + 1000)

        response = self.patch(client, {"active": True})

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_only_patch_is_allowed(self, client):
        response = client.put(
            self.url,
            {"active": True},
            content_type="application/json",
            **auth("owner"),
        )

        assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
