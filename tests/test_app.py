from io import BytesIO
import os
import re
import tempfile
import unittest

from PIL import Image
from PIL.TiffImagePlugin import IFDRational

from cleancampus import create_app
from cleancampus.utils import reset_rate_limits


def _make_jpeg_bytes(with_gps: bool = False) -> bytes:
    """Create a valid in-memory JPEG, optionally containing EXIF GPS tags."""
    img = Image.new("RGB", (32, 32), color=(34, 139, 34))
    buf = BytesIO()
    if with_gps:
        exif = img.getexif()
        gps_ifd = {
            1: "N",
            2: (IFDRational(19, 1), IFDRational(7, 1), IFDRational(2856, 100)),
            3: "E",
            4: (IFDRational(74, 1), IFDRational(9, 1), IFDRational(4248, 100)),
        }
        exif[34853] = gps_ifd
        img.save(buf, format="JPEG", exif=exif)
    else:
        img.save(buf, format="JPEG")
    buf.seek(0)
    return buf.getvalue()


class CleanCampusSecurityAndFeatureTestCase(unittest.TestCase):
    def setUp(self):
        reset_rate_limits()
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test.db")
        self.report_uploads = os.path.join(self.tmpdir.name, "uploads", "reports")
        self.resolved_uploads = os.path.join(self.tmpdir.name, "uploads", "resolved")

        self.app = create_app(
            test_config={
                "TESTING": True,
                "DISABLE_RATE_LIMIT": True,
                "DATABASE_PATH": self.db_path,
                "UPLOAD_FOLDER": os.path.join(self.tmpdir.name, "uploads"),
                "REPORT_UPLOAD_FOLDER": self.report_uploads,
                "RESOLVED_UPLOAD_FOLDER": self.resolved_uploads,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def _get_csrf(self, path: str = "/") -> str:
        resp = self.client.get(path)
        m = re.search(rb'<meta name="csrf-token" content="([^"]+)"', resp.data)
        self.assertIsNotNone(m, f"Missing csrf-token meta on {path}")
        return m.group(1).decode("utf-8")

    def _login(self, email: str, password: str):
        csrf = self._get_csrf("/auth/login")
        return self.client.post(
            "/auth/login",
            data={"csrf_token": csrf, "email": email, "password": password},
            follow_redirects=True,
        )

    def test_public_pages_and_security_headers(self):
        for path in ["/", "/report", "/map", "/status", "/leaderboard", "/auth/login", "/auth/register"]:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"Failed GET {path}")
            self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
            self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertIn("Content-Security-Policy", resp.headers)
        self.assertEqual(self.client.get("/qr-codes").status_code, 404)

    def test_csrf_blocks_forged_posts(self):
        resp = self.client.post(
            "/auth/login",
            data={"email": "admin@cleancampus.edu", "password": "admin123"},
        )
        self.assertEqual(resp.status_code, 403)

    def test_apis_are_hidden_from_unauthenticated_and_unauthorized_callers(self):
        csrf = self._get_csrf("/")
        # Unauthenticated callers get 404 on all APIs
        self.assertEqual(self.client.get("/api/reports").status_code, 404)
        self.assertEqual(self.client.get("/api/stats").status_code, 404)
        self.assertEqual(self.client.post("/api/reports/1/upvote", headers={"X-CSRF-Token": csrf}).status_code, 404)
        self.assertEqual(self.client.post("/api/exif-gps", headers={"X-CSRF-Token": csrf}).status_code, 404)

        # Student gets 404 on staff/admin APIs, 200 on upvote
        self._login("student@cleancampus.edu", "student123")
        csrf_student = self._get_csrf("/")
        self.assertEqual(self.client.get("/api/reports").status_code, 404)
        self.assertEqual(self.client.get("/api/stats").status_code, 404)
        up = self.client.post("/api/reports/1/upvote", headers={"X-CSRF-Token": csrf_student})
        self.assertEqual(up.status_code, 200)

        # Staff gets 200 on /api/reports, 404 on /api/stats
        self.client.post("/auth/logout", data={"csrf_token": csrf_student})
        self._login("staff@cleancampus.edu", "staff123")
        self.assertEqual(self.client.get("/api/reports").status_code, 200)
        self.assertEqual(self.client.get("/api/stats").status_code, 404)

        # Admin gets 200 on /api/stats
        csrf_staff = self._get_csrf("/")
        self.client.post("/auth/logout", data={"csrf_token": csrf_staff})
        self._login("admin@cleancampus.edu", "admin123")
        self.assertEqual(self.client.get("/api/stats").status_code, 200)

    def test_fake_image_upload_rejected_and_exif_stripped_on_save(self):
        csrf = self._get_csrf("/report")
        bad = self.client.post(
            "/report",
            data={
                "csrf_token": csrf,
                "name": "Attacker",
                "department": "CS",
                "area": "Canteen",
                "category": "Litter / Plastic",
                "severity": "Low",
                "description": "Polyglot attempt",
                "image": (BytesIO(b"<script>alert(1)</script>"), "evil.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"Invalid or corrupted image file", bad.data)
        self.assertEqual(len(os.listdir(self.report_uploads)), 0)

        # Valid JPEG with GPS EXIF: coordinates extracted, saved image stripped of EXIF
        jpeg_data = _make_jpeg_bytes(with_gps=True)
        ok = self.client.post(
            "/report",
            data={
                "csrf_token": csrf,
                "name": "Test Student",
                "department": "AI-ML",
                "area": "Canteen",
                "category": "Overflowing Bin",
                "severity": "High",
                "description": "Bin overflowing <script>alert('xss')</script>",
                "image": (BytesIO(jpeg_data), "waste.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(ok.status_code, 200)
        self.assertIn(b"19.124600, 74.161800", ok.data)
        # Stored XSS payload must be escaped
        self.assertNotIn(b"<script>alert('xss')</script>", ok.data)
        self.assertIn(b"&lt;script&gt;alert(", ok.data)

        saved_files = os.listdir(self.report_uploads)
        self.assertEqual(len(saved_files), 1)
        with Image.open(os.path.join(self.report_uploads, saved_files[0])) as saved_img:
            self.assertNotIn(34853, saved_img.getexif())

    def test_authenticated_exif_gps_api(self):
        self._login("student@cleancampus.edu", "student123")
        csrf = self._get_csrf("/report")
        jpeg_data = _make_jpeg_bytes(with_gps=True)
        resp = self.client.post(
            "/api/exif-gps",
            headers={"X-CSRF-Token": csrf},
            data={"image": (BytesIO(jpeg_data), "gps.jpg")},
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json()
        self.assertTrue(payload["found"])
        self.assertAlmostEqual(payload["latitude"], 19.1246, places=4)

    def test_staff_and_admin_workflows_with_csrf(self):
        self._login("staff@cleancampus.edu", "staff123")
        csrf = self._get_csrf("/staff/")
        proof_jpeg = _make_jpeg_bytes(with_gps=False)
        upd = self.client.post(
            "/staff/update/1",
            data={
                "csrf_token": csrf,
                "status": "Resolved",
                "note": "Cleared and sanitized",
                "resolved_image": (BytesIO(proof_jpeg), "after.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(upd.status_code, 200)
        self.assertIn(b"Resolved", upd.data)

        self.client.post("/auth/logout", data={"csrf_token": csrf})
        self._login("admin@cleancampus.edu", "admin123")
        csrf_admin = self._get_csrf("/admin/")
        assign = self.client.post(
            "/admin/assign/2",
            data={"csrf_token": csrf_admin, "assigned_to": "2", "severity": "Urgent", "status": "Assigned"},
            follow_redirects=True,
        )
        self.assertEqual(assign.status_code, 200)
        self.assertIn(b"Assigned", assign.data)

        csv_resp = self.client.get("/admin/export.csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn(b"Ticket Code,Reporter", csv_resp.data)

        # Admin creates a new cleaning staff account and that staff member logs in
        create_staff = self.client.post(
            "/admin/users/create",
            data={
                "csrf_token": csrf_admin,
                "name": "Mahesh Pawar",
                "email": "mahesh@cleancampus.edu",
                "department": "Housekeeping",
                "role": "staff",
                "password": "StaffPass123",
            },
            follow_redirects=True,
        )
        self.assertEqual(create_staff.status_code, 200)
        self.assertIn(b"Mahesh Pawar", create_staff.data)

        self.client.post("/auth/logout", data={"csrf_token": csrf_admin})
        staff_login = self._login("mahesh@cleancampus.edu", "StaffPass123")
        self.assertEqual(staff_login.status_code, 200)
        self.assertIn(b"Cleaning Staff Field Queue", staff_login.data)

        # Admin updates college campus location pin & home map reflects it
        csrf_mahesh = self._get_csrf("/staff/")
        self.client.post("/auth/logout", data={"csrf_token": csrf_mahesh})
        self._login("admin@cleancampus.edu", "admin123")
        csrf_camp = self._get_csrf("/admin/")
        camp_res = self.client.post(
            "/admin/campus",
            data={
                "csrf_token": csrf_camp,
                "campus_name": "Samarth Engineering College, Belhe",
                "campus_address": "Bangarwadi, Belhe, Pune",
                "campus_lat": "19.118187",
                "campus_lng": "74.174388",
            },
            follow_redirects=True,
        )
        self.assertEqual(camp_res.status_code, 200)
        self.assertIn(b"College location updated", camp_res.data)
        home = self.client.get("/")
        self.assertIn(b"19.118187", home.data)
        self.assertIn(b"74.174388", home.data)

    def test_registration_password_change_and_rate_limiting(self):
        csrf = self._get_csrf("/auth/register")
        reg = self.client.post(
            "/auth/register",
            data={
                "csrf_token": csrf,
                "name": "Secure Student",
                "email": "secure@cleancampus.edu",
                "department": "IT",
                "password": "Password123",
            },
            follow_redirects=True,
        )
        self.assertEqual(reg.status_code, 200)
        self.assertIn(b"Secure Student", reg.data)

        csrf_pw = self._get_csrf("/auth/password")
        pw_res = self.client.post(
            "/auth/password",
            data={
                "csrf_token": csrf_pw,
                "current_password": "Password123",
                "new_password": "NewPassword456",
                "confirm_password": "NewPassword456",
            },
            follow_redirects=True,
        )
        self.assertEqual(pw_res.status_code, 200)
        self.assertIn(b"Password updated", pw_res.data)

        # Verify login rate limit triggers 429 after 10 attempts
        self.app.config["DISABLE_RATE_LIMIT"] = False
        reset_rate_limits()
        csrf_out = self._get_csrf("/")
        self.client.post("/auth/logout", data={"csrf_token": csrf_out})
        csrf_login = self._get_csrf("/auth/login")
        statuses = []
        for _ in range(11):
            r = self.client.post(
                "/auth/login",
                data={"csrf_token": csrf_login, "email": "nobody@cleancampus.edu", "password": "wrong"},
            )
            statuses.append(r.status_code)
        self.assertEqual(statuses[-1], 429)

    def test_healthz_about_and_profile_showcase_routes(self):
        health = self.client.get("/healthz")
        self.assertEqual(health.status_code, 200)
        payload = health.get_json()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["developer"], "Vaishnav Gore")

        about = self.client.get("/about")
        self.assertEqual(about.status_code, 200)
        self.assertIn(b"Developed by Vaishnav Gore", about.data)

        # Unauthenticated /profile redirects to login
        anon_profile = self.client.get("/profile")
        self.assertEqual(anon_profile.status_code, 302)

        # Authenticated student sees their Eco-Profile and tier
        self._login("student@cleancampus.edu", "student123")
        profile = self.client.get("/profile")
        self.assertEqual(profile.status_code, 200)
        self.assertIn(b"Vaishnav Gore", profile.data)
        self.assertIn(b"Eco-Rank", profile.data)

        # Submit a photo report, then resolve it with proof photo -> interactive slider renders
        csrf_rep = self._get_csrf("/report")
        before_img = _make_jpeg_bytes(with_gps=True)
        rep = self.client.post(
            "/report",
            data={
                "csrf_token": csrf_rep,
                "area": "Canteen",
                "category": "Overflowing Bin",
                "severity": "High",
                "description": "Before/After slider verification ticket",
                "image": (BytesIO(before_img), "before.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(rep.status_code, 302)
        report_url = rep.headers["Location"]
        report_id = int(report_url.rstrip("/").split("/")[-1])

        self.client.post("/auth/logout", data={"csrf_token": csrf_rep})
        self._login("staff@cleancampus.edu", "staff123")
        csrf_st = self._get_csrf("/staff/")
        after_img = _make_jpeg_bytes(with_gps=False)
        self.client.post(
            f"/staff/update/{report_id}",
            data={
                "csrf_token": csrf_st,
                "status": "Resolved",
                "note": "Proof attached",
                "resolved_image": (BytesIO(after_img), "after.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        detail = self.client.get(f"/reports/{report_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"data-ba-compare", detail.data)
        self.assertIn(b"data-share-url", detail.data)


if __name__ == "__main__":
    unittest.main()
