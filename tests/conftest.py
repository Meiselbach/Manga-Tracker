import pytest


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user("luffy", password="x-pass-1234")


@pytest.fixture
def other(django_user_model):
    return django_user_model.objects.create_user("zoro", password="x-pass-1234")
