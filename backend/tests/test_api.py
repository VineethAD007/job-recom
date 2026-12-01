import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from werkzeug.security import check_password_hash

from app import app
from database import get_db_connection, init_db
from utils.security import request_counts


class ApiTests(unittest.TestCase):
    def setUp(self):
        request_counts.clear()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_config = {
            key: app.config[key]
            for key in ("DATABASE", "DATABASE_BACKEND", "SECRET_KEY")
        }
        app.config.update(
            DATABASE=str(Path(self.temp_dir.name) / "users.db"),
            DATABASE_BACKEND="sqlite",
            SECRET_KEY="test-secret-key",
        )
        init_db()
        self.client = app.test_client()

    def tearDown(self):
        app.config.update(self.previous_config)
        self.temp_dir.cleanup()

    def sign_in(self, client=None, email="student@example.com", password="password123"):
        target = client or self.client
        return target.post(
            "/api/register",
            json={"email": email, "password": password},
        )

    def test_health(self):
        self.assertEqual(self.client.get("/api/health").get_json()["status"], "ok")

    def test_recommend_ok(self):
        self.sign_in()
        r = self.client.post(
            "/api/recommend",
            json={
                "skills": ["Python", "SQL"],
                "experience": 1,
                "preferred_mode": "Remote",
            },
        )
        data = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(data["results"]), data["total_jobs"])
        self.assertIn("preference", data["results"][0]["parts"])
        self.assertTrue(data["results"][0]["reasons"])
        self.assertTrue(any(job["mode"] == "Onsite" for job in data["results"]))
        remote = next(job for job in data["results"] if job["mode"] == "Remote")
        self.assertEqual(remote["parts"]["preference"], 1.0)

    def test_empty_profile_recommendation_returns_low_score_results(self):
        self.sign_in()
        response = self.client.post("/api/recommend", json={"skills": []})
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["total_matches"], data["total_jobs"])
        self.assertTrue(all(result["score"] <= 40 for result in data["results"]))
        self.assertEqual(data["skill_gaps"], [])

    def test_recommend_bad_body(self):
        self.sign_in()
        self.assertEqual(self.client.post("/api/recommend", json={"skills": "python"}).status_code, 400)
        self.assertEqual(self.client.post("/api/recommend", json={"mode": "Moon"}).status_code, 400)
        self.assertEqual(
            self.client.post("/api/recommend", json={"mode": []}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/recommend", json={"preferred_mode": "Moon"}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/recommend", json={"preferred_mode": []}).status_code,
            400,
        )

    def test_job_not_found(self):
        self.sign_in()
        self.assertEqual(self.client.get("/api/jobs/9999").status_code, 404)

    def test_recommendations_require_login(self):
        self.assertEqual(self.client.get("/api/skills").status_code, 401)
        self.assertEqual(
            self.client.post("/api/recommend", json={"skills": ["Python"]}).status_code,
            401,
        )

    def test_all_user_data_api_routes_require_authentication(self):
        get_paths = (
            "/api/profile",
            "/api/saved-jobs",
            "/api/skills",
            "/api/cities",
            "/api/jobs",
            "/api/jobs/1",
            "/api/applications",
            "/api/applications/1",
            "/api/application-stats",
            "/api/roadmap",
        )
        for path in get_paths:
            with self.subTest(method="GET", path=path):
                self.assertEqual(self.client.get(path).status_code, 401)

        mutation_requests = (
            ("put", "/api/profile", {}),
            ("put", "/api/jobs/1/interaction", {"status": "saved"}),
            ("post", "/api/applications", {"job_id": 1}),
            ("put", "/api/applications/1", {"status": "Rejected"}),
            ("delete", "/api/applications/1", None),
            ("post", "/api/roadmap", {"job_ids": [1]}),
            ("put", "/api/roadmap/progress", {"skill": "Python", "status": "learning"}),
            ("post", "/api/recommend", {"skills": ["Python"]}),
        )
        for method, path, body in mutation_requests:
            with self.subTest(method=method.upper(), path=path):
                response = getattr(self.client, method)(path, json=body)
                self.assertEqual(response.status_code, 401)

    def test_register_login_and_logout(self):
        registered = self.client.post(
            "/api/register",
            json={"email": "Student@Example.com", "password": "password123"},
        )
        self.assertEqual(registered.status_code, 201)
        self.assertEqual(registered.get_json()["email"], "student@example.com")
        self.assertTrue(self.client.get("/api/session").get_json()["authenticated"])
        self.assertEqual(self.client.get("/api/skills").status_code, 200)
        self.assertEqual(self.client.post("/api/logout").status_code, 200)
        self.assertFalse(self.client.get("/api/session").get_json()["authenticated"])
        self.assertEqual(
            self.client.post(
                "/api/login",
                json={"email": "STUDENT@example.com", "password": "password123"},
            ).status_code,
            200,
        )
        self.assertTrue(self.client.get("/api/session").get_json()["authenticated"])

    def test_csrf_tokens_guard_registration_login_logout_and_other_mutations(self):
        origin = "http://localhost:8000"
        payload = {"email": "csrf@example.com", "password": "password123"}
        self.assertEqual(
            self.client.post(
                "/api/register",
                json=payload,
                headers={"Origin": origin},
            ).status_code,
            403,
        )

        csrf = self.client.get("/api/csrf").get_json()["token"]
        valid_headers = {"Origin": origin, "X-CSRF-Token": csrf}
        self.assertEqual(
            self.client.post(
                "/api/register",
                json=payload,
                headers={**valid_headers, "X-CSRF-Token": "invalid"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/api/register", json=payload, headers=valid_headers).status_code,
            201,
        )

        authenticated_token = self.client.get("/api/csrf").get_json()["token"]
        self.assertNotEqual(authenticated_token, csrf)
        self.assertEqual(
            self.client.post(
                "/api/logout",
                headers={"Origin": origin, "X-CSRF-Token": authenticated_token},
            ).status_code,
            200,
        )

        anonymous_token = self.client.get("/api/csrf").get_json()["token"]
        login = self.client.post(
            "/api/login",
            json=payload,
            headers={"Origin": origin, "X-CSRF-Token": anonymous_token},
        )
        self.assertEqual(login.status_code, 200)

        login_token = self.client.get("/api/csrf").get_json()["token"]
        recommendation = self.client.post(
            "/api/recommend",
            json={"skills": ["Python"]},
            headers={"Origin": origin, "X-CSRF-Token": login_token},
        )
        self.assertEqual(recommendation.status_code, 200)

    def test_authenticated_sessions_are_permanent_and_cookie_is_http_only(self):
        self.sign_in(email="session@example.com")
        response = self.client.post(
            "/api/login",
            json={"email": "session@example.com", "password": "password123"},
        )
        self.assertIn("HttpOnly", response.headers.get("Set-Cookie", ""))
        self.assertIn("SameSite=Lax", response.headers.get("Set-Cookie", ""))
        self.assertIn("Expires=", response.headers.get("Set-Cookie", ""))
        with self.client.session_transaction() as current_session:
            self.assertTrue(current_session.permanent)

    def test_password_is_stored_as_a_scrypt_hash(self):
        self.sign_in()
        with closing(sqlite3.connect(app.config["DATABASE"])) as db:
            password_hash = db.execute(
                "SELECT password_hash FROM users WHERE email = ?",
                ("student@example.com",),
            ).fetchone()[0]
        self.assertTrue(password_hash.startswith("scrypt:"))
        self.assertNotEqual(password_hash, "password123")
        self.assertTrue(check_password_hash(password_hash, "password123"))
        self.assertFalse(check_password_hash(password_hash, "incorrect"))

    def test_registration_validation_and_duplicate_email(self):
        invalid = self.client.post(
            "/api/register",
            json={"email": "not-an-email", "password": "short"},
        )
        self.assertEqual(invalid.status_code, 400)
        payload = {"email": "student@example.com", "password": "password123"}
        self.assertEqual(self.client.post("/api/register", json=payload).status_code, 201)
        self.assertEqual(self.client.post("/api/register", json=payload).status_code, 409)

    def test_login_rejects_wrong_password(self):
        self.sign_in()
        self.client.post("/api/logout")
        response = self.client.post(
            "/api/login",
            json={"email": "student@example.com", "password": "wrongpass"},
        )
        self.assertEqual(response.status_code, 401)

    def test_profile_and_job_interaction_persist(self):
        self.sign_in()
        profile = self.client.put(
            "/api/profile",
            json={"skills": ["Python", "SQL"], "exp": 2, "city": "Bengaluru", "mode": "Hybrid", "sal": 10},
        )
        self.assertEqual(profile.status_code, 200)
        self.assertEqual(
            self.client.get("/api/profile").get_json()["profile"]["skills"],
            ["Python", "SQL"],
        )
        saved = self.client.put(
            "/api/jobs/1/interaction",
            json={"status": "saved"},
        )
        self.assertEqual(saved.status_code, 200)
        interactions = self.client.get("/api/saved-jobs").get_json()["interactions"]
        self.assertEqual(len(interactions), 1)
        self.assertEqual(interactions[0]["id"], 1)
        self.assertEqual(
            self.client.delete("/api/jobs/1/interaction").status_code,
            200,
        )

    def test_malformed_profile_interaction_and_recommendation_inputs_return_400(self):
        self.sign_in()
        invalid_requests = (
            ("/api/profile", "put", {"skills": None}),
            ("/api/profile", "put", {"mode": []}),
            ("/api/jobs/1/interaction", "put", {"status": []}),
            ("/api/recommend", "post", {"sort": []}),
            ("/api/recommend", "post", {"city": []}),
            ("/api/recommend", "post", {"experience": True}),
        )
        for path, method, body in invalid_requests:
            with self.subTest(path=path, body=body):
                response = getattr(self.client, method)(path, json=body)
                self.assertEqual(response.status_code, 400)

    def test_database_connections_enforce_foreign_keys(self):
        self.sign_in()
        db = get_db_connection()
        try:
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    "INSERT INTO skill_learning_progress (user_id, skill, status) VALUES (?, ?, ?)",
                    (9999, "Python", "learning"),
                )
        finally:
            db.close()

    def test_application_crud_filters_and_stats(self):
        self.sign_in()
        created = self.client.post(
            "/api/applications",
            json={
                "job_id": 1,
                "status": "Applied",
                "application_date": "2026-03-12",
                "notes": "Follow up next week",
            },
        )
        self.assertEqual(created.status_code, 201)
        application = created.get_json()["application"]
        application_id = application["id"]
        self.assertEqual(application["job"]["id"], 1)
        self.assertEqual(application["notes"], "Follow up next week")
        self.assertEqual(
            self.client.post("/api/applications", json={"job_id": 1}).status_code,
            409,
        )
        self.assertEqual(
            self.client.get("/api/applications").get_json()["applications"][0]["id"],
            application_id,
        )
        self.assertEqual(
            self.client.get("/api/applications?status=Applied&start_date=2026-03-01&end_date=2026-03-31")
            .get_json()["applications"][0]["id"],
            application_id,
        )
        self.assertEqual(
            self.client.get("/api/applications?status=Interview").get_json()["applications"],
            [],
        )
        self.assertEqual(self.client.get("/api/application-stats").get_json()["total"], 1)
        self.assertEqual(
            self.client.get(f"/api/applications/{application_id}").status_code,
            200,
        )

        updated = self.client.put(
            f"/api/applications/{application_id}",
            json={
                "status": "Interview",
                "application_date": "2026-03-15",
                "notes": "Interview scheduled",
            },
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["application"]["status"], "Interview")
        self.assertEqual(
            self.client.get("/api/application-stats").get_json()["statuses"]["Interview"],
            1,
        )
        deleted = self.client.delete(f"/api/applications/{application_id}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get("/api/applications").get_json()["applications"], [])
        self.assertEqual(self.client.delete(f"/api/applications/{application_id}").status_code, 404)

    def test_application_validation_and_authentication(self):
        self.assertEqual(self.client.get("/api/applications").status_code, 401)
        self.assertEqual(self.client.get("/api/application-stats").status_code, 401)
        self.assertEqual(
            self.client.post("/api/applications", json={"job_id": 1}).status_code,
            401,
        )
        self.assertEqual(self.client.get("/api/applications/1").status_code, 401)
        self.assertEqual(
            self.client.put("/api/applications/1", json={"status": "Rejected"}).status_code,
            401,
        )
        self.assertEqual(self.client.delete("/api/applications/1").status_code, 401)
        self.sign_in()
        invalid_payloads = [
            {"job_id": True},
            {"job_id": 9999},
            {"job_id": 1, "status": "In progress"},
            {"job_id": 1, "application_date": "2026-02-30"},
            {"job_id": 1, "notes": "x" * 2001},
        ]
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                self.assertIn(self.client.post("/api/applications", json=payload).status_code, {400, 404})
        self.assertEqual(self.client.get("/api/applications?status=Unknown").status_code, 400)
        self.assertEqual(self.client.get("/api/applications?start_date=2026-99-99").status_code, 400)
        self.assertEqual(
            self.client.get("/api/applications?start_date=2026-03-02&end_date=2026-03-01").status_code,
            400,
        )
        application_id = self.client.post(
            "/api/applications",
            json={"job_id": 1},
        ).get_json()["application"]["id"]
        for invalid_update in (
            {"status": "Unknown"},
            {"application_date": "2026-02-30"},
            {"notes": "x" * 2001},
        ):
            with self.subTest(invalid_update=invalid_update):
                self.assertEqual(
                    self.client.put(f"/api/applications/{application_id}", json=invalid_update).status_code,
                    400,
                )

    def test_applications_are_isolated_between_users(self):
        self.sign_in()
        created = self.client.post("/api/applications", json={"job_id": 1})
        application_id = created.get_json()["application"]["id"]

        other_user = app.test_client()
        self.assertEqual(
            self.sign_in(other_user, email="other@example.com").status_code,
            201,
        )
        self.assertEqual(other_user.get("/api/applications").get_json()["applications"], [])
        self.assertEqual(other_user.get(f"/api/applications/{application_id}").status_code, 404)
        self.assertEqual(
            other_user.put(f"/api/applications/{application_id}", json={"status": "Rejected"}).status_code,
            404,
        )
        self.assertEqual(other_user.delete(f"/api/applications/{application_id}").status_code, 404)
        self.assertEqual(
            other_user.get("/api/application-stats").get_json()["total"],
            0,
        )

    def test_saving_same_job_is_idempotent(self):
        self.sign_in()
        for _ in range(2):
            self.assertEqual(
                self.client.put("/api/jobs/1/interaction", json={"status": "saved"}).status_code,
                200,
            )
        interactions = self.client.get("/api/saved-jobs").get_json()["interactions"]
        self.assertEqual(len([job for job in interactions if job["id"] == 1]), 1)

    def test_roadmap_prioritizes_job_gaps_and_recalculates_completed_skills(self):
        self.sign_in()
        self.client.put(
            "/api/profile",
            json={"skills": ["Python", "HTML", "CSS"]},
        )
        response = self.client.post(
            "/api/roadmap",
            json={"job_ids": [6], "skills": ["Python", "HTML", "CSS"]},
        )
        self.assertEqual(response.status_code, 200)
        roadmap = response.get_json()
        self.assertEqual(roadmap["roles"][0]["title"], "Data Scientist")
        self.assertEqual(roadmap["roles"][0]["matched_required"], 1)
        skills = {step["skill"]: step for step in roadmap["steps"]}
        self.assertTrue(
            {"Statistics", "Machine Learning", "SQL", "NumPy", "Pandas"}.issubset(skills)
        )
        self.assertEqual(skills["NumPy"]["stage"], "Beginner")
        self.assertEqual(skills["Machine Learning"]["stage"], "Intermediate")
        self.assertGreater(skills["Statistics"]["estimated_hours"], 0)
        self.assertGreater(skills["SQL"]["priority"], skills["TensorFlow"]["priority"])
        self.assertIn("rough self-study estimates", roadmap["estimate_note"])
        self.assertTrue(skills["Statistics"]["resource"]["url"].startswith("https://"))
        initial_compatibility = roadmap["roles"][0]["compatibility"]

        self.assertEqual(
            self.client.put(
                "/api/roadmap/progress",
                json={"skill": "NumPy", "status": "learning"},
            ).status_code,
            200,
        )
        completed = self.client.put(
            "/api/roadmap/progress",
            json={"skill": "Machine Learning", "status": "completed"},
        )
        self.assertEqual(completed.status_code, 200)
        self.assertIn("Machine Learning", completed.get_json()["profile_skills"])
        updated = self.client.get("/api/roadmap").get_json()
        self.assertEqual(updated["selected_job_ids"], [6])
        self.assertGreater(updated["roles"][0]["compatibility"], initial_compatibility)
        updated_steps = {step["skill"]: step for step in updated["steps"]}
        self.assertEqual(updated_steps["Machine Learning"]["status"], "completed")
        self.assertEqual(updated_steps["NumPy"]["status"], "learning")
        self.assertEqual(updated["stats"]["completed_count"], 1)
        self.assertEqual(updated["stats"]["learning_count"], 1)
        self.assertEqual(
            self.client.put(
                "/api/roadmap/progress",
                json={"skill": "NumPy", "status": "planned"},
            ).get_json()["progress"]["status"],
            "planned",
        )

    def test_roadmap_validation_authentication_and_user_isolation(self):
        self.assertEqual(self.client.get("/api/roadmap").status_code, 401)
        self.assertEqual(
            self.client.post("/api/roadmap", json={"job_ids": [6]}).status_code,
            401,
        )
        self.assertEqual(
            self.client.put(
                "/api/roadmap/progress",
                json={"skill": "SQL", "status": "learning"},
            ).status_code,
            401,
        )

        self.sign_in()
        self.assertEqual(self.client.post("/api/roadmap", json={}).status_code, 400)
        self.assertEqual(
            self.client.post("/api/roadmap", json={"job_ids": [True]}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/roadmap", json={"job_ids": [9999]}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/roadmap",
                json={"job_ids": [6], "skills": ["x" * 81]},
            ).status_code,
            400,
        )
        for invalid_status in ("started", [], None):
            with self.subTest(status=invalid_status):
                self.assertEqual(
                    self.client.put(
                        "/api/roadmap/progress",
                        json={"skill": "SQL", "status": invalid_status},
                    ).status_code,
                    400,
                )
        self.assertEqual(
            self.client.put(
                "/api/roadmap/progress",
                json={"skill": "Made Up Skill", "status": "learning"},
            ).status_code,
            400,
        )

        self.client.post(
            "/api/roadmap",
            json={"job_ids": [6], "skills": ["Python"]},
        )
        self.client.put(
            "/api/roadmap/progress",
            json={"skill": "Statistics", "status": "learning"},
        )
        other_user = app.test_client()
        self.assertEqual(
            self.sign_in(other_user, email="roadmap-other@example.com").status_code,
            201,
        )
        other_roadmap = other_user.get("/api/roadmap").get_json()
        self.assertEqual(other_roadmap["selected_job_ids"], [])
        self.assertEqual(other_roadmap["steps"], [])
        other_user.post(
            "/api/roadmap",
            json={"job_ids": [6], "skills": ["Python"]},
        )
        other_steps = {
            step["skill"]: step
            for step in other_user.get("/api/roadmap").get_json()["steps"]
        }
        self.assertEqual(other_steps["Statistics"]["status"], "planned")
        own_steps = {
            step["skill"]: step
            for step in self.client.get("/api/roadmap").get_json()["steps"]
        }
        self.assertEqual(own_steps["Statistics"]["status"], "learning")


if __name__ == "__main__":
    unittest.main()
