from unittest.mock import patch

from django.test import SimpleTestCase

from gitea.client import GiteaClient


class GiteaClientTests(SimpleTestCase):
    def test_client_init_and_urls(self):
        client = GiteaClient(
            base_url="http://git.local:3000",
            token="test-token",
        )
        self.assertEqual(client.base_url, "http://git.local:3000")
        self.assertEqual(client.api_url, "http://git.local:3000/api/v1")
        self.assertEqual(client.token, "test-token")
        headers = client._get_headers()
        self.assertIn("Authorization", headers)
        self.assertEqual(headers["Authorization"], "token test-token")

    @patch.object(GiteaClient, "_request", return_value={})
    def test_add_and_remove_collaborator(self, mock_request):
        client = GiteaClient(
            base_url="http://git.local:3000",
            token="test-token",
        )
        client.add_repo_collaborator(
            "department-oer", "python-101", "teacher1", permission="write"
        )
        mock_request.assert_called_with(
            "PUT",
            "/repos/department-oer/python-101/collaborators/teacher1",
            json={"permission": "write"},
        )
        client.remove_repo_collaborator("department-oer", "python-101", "teacher1")
        mock_request.assert_called_with(
            "DELETE",
            "/repos/department-oer/python-101/collaborators/teacher1",
        )

    @patch.object(GiteaClient, "_request", return_value={"id": 1})
    def test_update_user_repo_limit(self, mock_request):
        client = GiteaClient(
            base_url="http://git.local:3000",
            token="test-token",
        )
        client.update_user("student1", max_repo_creation=0)
        mock_request.assert_called_with(
            "PATCH",
            "/admin/users/student1",
            json={"max_repo_creation": 0},
        )
