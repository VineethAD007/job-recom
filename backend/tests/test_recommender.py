import unittest

from sklearn.metrics.pairwise import cosine_similarity

from services.recommender import Recommender, _norm


class RecommenderTests(unittest.TestCase):
    def setUp(self):
        self.engine = Recommender()

    def test_ml_profile_ranks_ml_job_first(self):
        res = self.engine.recommend(
            ["Python", "Machine Learning", "PyTorch", "SQL"], experience=2, city="Bengaluru"
        )
        self.assertEqual(res[0]["title"], "Machine Learning Engineer")
        self.assertGreater(res[0]["score"], 80)

    def test_no_skills_gives_low_scores(self):
        res = self.engine.recommend([], experience=0)
        self.assertTrue(all(r["score"] <= 40 for r in res))

    def test_mode_filter(self):
        res = self.engine.recommend(["Python"], mode="Remote")
        self.assertTrue(res and all(r["mode"] == "Remote" for r in res))

    def test_skill_gaps_only_lists_missing_required(self):
        res = self.engine.recommend(["Python"])
        gaps = self.engine.skill_gaps(res)
        self.assertTrue(gaps)
        self.assertNotIn("Python", [g["skill"] for g in gaps])

    def test_scores_in_range(self):
        for r in self.engine.recommend(["SQL", "Excel"], experience=12, min_salary=50):
            self.assertTrue(0 <= r["score"] <= 100)

    def test_skill_aliases_are_normalized(self):
        js_result = self.engine.recommend(["JS"], experience=2)
        ml_result = self.engine.recommend(["ML"], experience=2)
        self.assertGreater(js_result[0]["score"], 0)
        self.assertGreater(ml_result[0]["score"], 0)
        self.assertEqual(_norm("ML"), _norm("Machine Learning"))
        self.assertEqual(_norm("JS"), _norm("JavaScript"))
        self.assertEqual(_norm("React.js"), _norm("React"))
        self.assertNotEqual(_norm("HTML"), _norm("CSS"))
        self.assertNotEqual(_norm("HTML"), _norm("HTML/CSS"))
        js_full_stack = next(
            job for job in self.engine.recommend(["JS"]) if job["id"] == 3
        )
        react_frontend = next(
            job for job in self.engine.recommend(["React.js"]) if job["id"] == 4
        )
        ml_engineer = next(
            job for job in self.engine.recommend(["ML"]) if job["id"] == 1
        )
        self.assertIn("JavaScript", js_full_stack["matched_required"])
        self.assertIn("React", react_frontend["matched_required"])
        self.assertIn("Machine Learning", ml_engineer["matched_required"])

    def test_related_skills_get_partial_credit_without_claiming_required_match(self):
        job = {
            "id": 101,
            "title": "Deep Learning Engineer",
            "company": "Example Labs",
            "city": "Remote",
            "mode": "Remote",
            "exp_min": 0,
            "exp_max": 3,
            "salary_min": 0,
            "salary_max": 20,
            "required": ["TensorFlow"],
            "nice": [],
        }
        engine = Recommender([job])

        related = engine.recommend(["PyTorch"])[0]
        unrelated = engine.recommend(["Python"])[0]

        self.assertEqual(related["missing_required"], ["TensorFlow"])
        self.assertEqual(
            related["related_required"],
            [{"required": "TensorFlow", "candidate": "PyTorch"}],
        )
        self.assertEqual(unrelated["related_required"], [])
        self.assertGreater(related["parts"]["skills"], unrelated["parts"]["skills"])
        self.assertLess(related["parts"]["skills"], 1)

    def test_preferred_mode_is_soft_and_mode_filter_remains_hard(self):
        preferred = self.engine.recommend(["JavaScript"], preferred_mode="Remote")
        remote_job = next(job for job in preferred if job["mode"] == "Remote")
        onsite_job = next(job for job in preferred if job["mode"] == "Onsite")
        self.assertEqual(remote_job["parts"]["preference"], 1.0)
        self.assertLess(onsite_job["parts"]["preference"], 1.0)

        filtered = self.engine.recommend(["JavaScript"], mode="Remote", preferred_mode="Onsite")
        self.assertTrue(filtered)
        self.assertTrue(all(job["mode"] == "Remote" for job in filtered))

    def test_empty_incomplete_and_duplicate_job_data(self):
        self.assertEqual(Recommender([]).recommend(["Python"]), [])

        incomplete = Recommender([{"id": None, "title": "Unspecified role"}])
        result = incomplete.recommend(["Python"])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], 1)
        self.assertEqual(result[0]["required"], [])
        self.assertTrue(0 <= result[0]["score"] <= 100)

        duplicate = {
            "id": 103,
            "title": "Backend Engineer",
            "company": "Example Labs",
            "city": "Pune",
            "mode": "Hybrid",
            "required": ["Python"],
            "nice": [],
        }
        deduplicated = Recommender([duplicate, {**duplicate, "id": 104}])
        self.assertEqual(len(deduplicated.recommend(["Python"])), 1)

    def test_explanations_and_ranking_are_consistent(self):
        profile = {
            "skills": ["Python", "Machine Learning", "PyTorch", "SQL"],
            "experience": 2,
            "city": "Bengaluru",
            "preferred_mode": "Hybrid",
        }
        first = self.engine.recommend(**profile)
        second = self.engine.recommend(**profile)

        self.assertEqual([job["id"] for job in first], [job["id"] for job in second])
        self.assertEqual(
            first[0]["id"],
            self._legacy_top_job(profile["skills"], profile["experience"], profile["city"]),
        )
        self.assertEqual(
            set(first[0]["parts"]),
            {"skills", "experience", "location", "salary", "preference"},
        )
        self.assertTrue(first[0]["reasons"])
        self.assertTrue(all(0 <= job["score"] <= 100 for job in first))
        self.assertEqual(
            [job["score"] for job in first],
            sorted((job["score"] for job in first), reverse=True),
        )

    def test_skill_gaps_prioritize_frequent_required_skills(self):
        gaps = Recommender.skill_gaps([
            {"id": 1, "score": 90, "missing_required": ["Python", "SQL"]},
            {"id": 2, "score": 80, "missing_required": ["Python"]},
            {"id": 3, "score": 70, "missing_required": ["SQL"]},
        ])
        self.assertEqual({gap["skill"]: gap["jobs"] for gap in gaps}, {"Python": 2, "SQL": 2})
        self.assertIn("priority", gaps[0])
        self.assertEqual(gaps[0]["priority"], 100)
        self.assertTrue(all(0 <= gap["priority"] <= 100 for gap in gaps))

    def _legacy_top_job(self, skills, experience, city):
        """Calculate the pre-upgrade ranking for a fixed-profile regression comparison."""
        user_skills = {_norm(skill) for skill in skills}
        user_vector = self.engine.vectorizer.transform([sorted(user_skills)])
        cosines = cosine_similarity(user_vector, self.engine.job_matrix)[0]
        scored = []

        for job, cosine in zip(self.engine.jobs, cosines):
            required = [skill for skill in job["required"] if _norm(skill) in user_skills]
            nice = [skill for skill in job["nice"] if _norm(skill) in user_skills]
            total_weight = 2 * len(job["required"]) + len(job["nice"])
            overlap = (2 * len(required) + len(nice)) / total_weight if total_weight else 0
            skills_score = 0.7 * overlap + 0.3 * float(cosine)
            exp_score = self.engine._experience_score(experience, job)
            location_score = self.engine._location_score(city, job)
            salary_score = self.engine._salary_score(0, job)
            total = (
                0.60 * skills_score
                + 0.20 * exp_score
                + 0.10 * location_score
                + 0.10 * salary_score
            )
            scored.append((round(total * 100), job))

        scored.sort(key=lambda result: result[0], reverse=True)
        return scored[0][1]["id"]


if __name__ == "__main__":
    unittest.main()
