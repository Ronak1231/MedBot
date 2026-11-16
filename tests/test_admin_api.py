import unittest

from fastapi.testclient import TestClient

from api.main import app


class CloudAdminRouteTests(unittest.TestCase):
    def test_pdf_admin_routes_are_not_exposed(self):
        client = TestClient(app)
        routes = (
            ("GET", "/api/admin/documents"),
            ("POST", "/api/admin/documents"),
            ("DELETE", "/api/admin/documents?source=book.pdf"),
        )

        for method, path in routes:
            response = client.request(method, path)
            self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
