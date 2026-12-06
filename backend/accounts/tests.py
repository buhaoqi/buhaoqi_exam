from django.test import TestCase
from rest_framework.test import APIClient
from .models import User


class StudentAuthTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_register_login_logout(self):
        response = self.client.post("/api/accounts/register/", {
            "username": "learner01", "password": "StrongPass_928!", "nickname": "小明"
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        token = response.data["token"]
        self.assertEqual(response.data["user"]["nickname"], "小明")
        self.assertTrue(User.objects.get(username="learner01").check_password("StrongPass_928!"))

        login = self.client.post("/api/accounts/login/", {
            "username": "learner01", "password": "StrongPass_928!"
        }, format="json")
        self.assertEqual(login.status_code, 200, login.data)
        self.assertEqual(login.data["token"], token)

        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        logout = self.client.post("/api/accounts/logout/")
        self.assertEqual(logout.status_code, 204)

    def test_rejects_duplicate_username_and_weak_password(self):
        User.objects.create_user(username="learner02", password="GoodPass_928!")
        duplicate = self.client.post("/api/accounts/register/", {
            "username": "learner02", "password": "GoodPass_928!"
        }, format="json")
        weak = self.client.post("/api/accounts/register/", {
            "username": "learner03", "password": "123"
        }, format="json")
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(weak.status_code, 400)

# Create your tests here.
