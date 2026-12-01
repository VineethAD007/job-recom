"""Career roadmap builder: skill prerequisites, stage grouping, and free resources."""
from services.recommender import _norm

ROADMAP_PREREQUISITES = {
    "machine learning": ("NumPy", "Pandas", "Statistics"),
    "tensorflow": ("Machine Learning",),
    "pytorch": ("Machine Learning",),
    "nlp": ("Machine Learning",),
    "transformers": ("NLP",),
    "react": ("JavaScript", "HTML/CSS"),
    "node.js": ("JavaScript",),
    "spring boot": ("Java",),
    "docker": ("Linux",),
    "kubernetes": ("Docker",),
    "ci/cd": ("Git",),
    "terraform": ("AWS",),
    "aws": ("Linux", "Networking"),
    "power bi": ("SQL",),
    "android": ("Kotlin",),
    "opencv": ("Python", "NumPy"),
    "data visualization": ("Statistics",),
}

ROADMAP_BEGINNER_SKILLS = {
    "python", "sql", "statistics", "numpy", "pandas", "java", "javascript",
    "html/css", "data structures", "git", "linux", "networking", "excel",
    "kotlin",
}
ROADMAP_ADVANCED_SKILLS = {
    "pytorch", "tensorflow", "transformers", "kubernetes", "microservices",
    "security",
}

ROADMAP_HOURS = {
    "python": 40,
    "sql": 20,
    "statistics": 30,
    "numpy": 15,
    "pandas": 20,
    "machine learning": 60,
    "tensorflow": 30,
    "pytorch": 30,
    "data visualization": 18,
    "aws": 35,
    "kubernetes": 30,
}

FREE_LEARNING_RESOURCES = {
    "python": {
        "title": "The Python Tutorial",
        "url": "https://docs.python.org/3/tutorial/",
        "provider": "Python documentation",
    },
    "statistics": {
        "title": "OpenIntro Statistics (free textbook)",
        "url": "https://www.openintro.org/book/os/",
        "provider": "OpenIntro",
    },
    "numpy": {
        "title": "NumPy learning resources",
        "url": "https://numpy.org/learn/",
        "provider": "NumPy",
    },
    "pandas": {
        "title": "Getting started tutorials",
        "url": "https://pandas.pydata.org/docs/getting_started/intro_tutorials/",
        "provider": "pandas",
    },
    "sql": {
        "title": "Interactive SQL lessons",
        "url": "https://sqlbolt.com/",
        "provider": "SQLBolt",
    },
    "machine learning": {
        "title": "Machine Learning Crash Course",
        "url": "https://developers.google.com/machine-learning/crash-course",
        "provider": "Google",
    },
    "tensorflow": {
        "title": "TensorFlow tutorials",
        "url": "https://www.tensorflow.org/tutorials",
        "provider": "TensorFlow",
    },
    "aws": {
        "title": "Free digital training",
        "url": "https://aws.amazon.com/training/digital/",
        "provider": "AWS Skill Builder",
    },
    "data visualization": {
        "title": "Matplotlib tutorials",
        "url": "https://matplotlib.org/stable/tutorials/index.html",
        "provider": "Matplotlib",
    },
    "linux": {
        "title": "Linux Journey",
        "url": "https://linuxjourney.com/",
        "provider": "Linux Journey",
    },
    "javascript": {
        "title": "JavaScript Guide",
        "url": "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide",
        "provider": "MDN",
    },
    "react": {
        "title": "Quick Start",
        "url": "https://react.dev/learn",
        "provider": "React",
    },
    "docker": {
        "title": "Docker Learn",
        "url": "https://docs.docker.com/learn/",
        "provider": "Docker",
    },
    "git": {
        "title": "Pro Git book",
        "url": "https://git-scm.com/book/en/v2",
        "provider": "Git",
    },
    "power bi": {
        "title": "Power BI training",
        "url": "https://learn.microsoft.com/en-us/training/powerplatform/power-bi",
        "provider": "Microsoft Learn",
    },
}


def roadmap_skill_labels(engine):
    """Map normalized skill tokens to canonical display labels."""
    labels = {_norm(skill): skill for skill in engine.all_skills()}
    for parent, prerequisites in ROADMAP_PREREQUISITES.items():
        labels.setdefault(parent, parent.title())
        labels.update({_norm(skill): skill for skill in prerequisites})
    return labels


def build_roadmap_response(engine, job_ids, skills, progress):
    """Compute staged learning steps, prerequisites, and role compatibility metrics."""
    selected_jobs = [job for job in engine.jobs if job["id"] in job_ids]
    normalized_skills = {_norm(skill) for skill in skills if _norm(skill)}
    labels = roadmap_skill_labels(engine)
    entries = {}

    def add_entry(
        skill,
        required_for=(),
        preferred_for=(),
        prerequisite_for=(),
        prerequisite_weight=0,
    ):
        normalized = _norm(skill)
        if not normalized:
            return
        entry = entries.setdefault(normalized, {
            "skill": labels.get(normalized, skill),
            "required_for": set(),
            "preferred_for": set(),
            "prerequisite_for": set(),
            "prerequisite_weight": 0,
        })
        entry["required_for"].update(required_for)
        entry["preferred_for"].update(preferred_for)
        entry["prerequisite_for"].update(prerequisite_for)
        entry["prerequisite_weight"] = max(
            entry["prerequisite_weight"], prerequisite_weight
        )

    missing_roots = []
    for job in selected_jobs:
        for skill in job["required"]:
            normalized = _norm(skill)
            if normalized not in normalized_skills:
                add_entry(skill, required_for=(job["title"],))
                missing_roots.append((skill, "required"))
            elif progress.get(normalized) in {"learning", "completed"}:
                add_entry(skill, required_for=(job["title"],))
        for skill in job["nice"]:
            normalized = _norm(skill)
            if normalized not in normalized_skills:
                add_entry(skill, preferred_for=(job["title"],))
                missing_roots.append((skill, "preferred"))
            elif progress.get(normalized) in {"learning", "completed"}:
                add_entry(skill, preferred_for=(job["title"],))

    def add_prerequisites(skill, visited, parent_weight):
        normalized = _norm(skill)
        if normalized in visited:
            return
        visited.add(normalized)
        for prerequisite in ROADMAP_PREREQUISITES.get(normalized, ()):
            prerequisite_norm = _norm(prerequisite)
            if (
                prerequisite_norm not in normalized_skills
                or progress.get(prerequisite_norm) in {"learning", "completed"}
            ):
                add_entry(
                    prerequisite,
                    prerequisite_for=(skill,),
                    prerequisite_weight=parent_weight * 0.75,
                )
            add_prerequisites(prerequisite, visited, parent_weight * 0.75)

    for skill, requirement_type in missing_roots:
        add_prerequisites(skill, set(), 3 if requirement_type == "required" else 1)

    visible_skills = {
        _norm(skill)
        for job in selected_jobs
        for skill in job["required"] + job["nice"]
    }
    for normalized, status in progress.items():
        if status in {"learning", "completed"} and (
            normalized in visible_skills or normalized in entries
        ):
            add_entry(labels.get(normalized, normalized.title()))

    recommendations = engine.recommend(
        skills=skills,
        experience=0,
        city="Anywhere",
        mode="Any",
        min_salary=0,
        preferred_mode="Any",
    )
    recommendations_by_id = {job["id"]: job for job in recommendations}
    roles = []
    for job in selected_jobs:
        match = recommendations_by_id[job["id"]]
        matched_count = sum(_norm(skill) in normalized_skills for skill in job["required"])
        required_count = len(job["required"])
        roles.append({
            "id": job["id"],
            "title": job["title"],
            "company": job["company"],
            "compatibility": round(match["parts"]["skills"] * 100),
            "matched_required": matched_count,
            "required_count": required_count,
            "required_coverage": round(100 * matched_count / required_count) if required_count else 100,
        })

    for normalized, entry in entries.items():
        is_direct = bool(entry["required_for"] or entry["preferred_for"])
        direct_weight = 3 * len(entry["required_for"]) + len(entry["preferred_for"])
        entry["priority_weight"] = max(
            direct_weight, entry["prerequisite_weight"]
        )
        entry["is_prerequisite"] = not is_direct and bool(entry["prerequisite_for"])
        entry["status"] = progress.get(normalized, "planned")
        entry["stage"] = (
            "Beginner" if normalized in ROADMAP_BEGINNER_SKILLS
            else "Advanced" if normalized in ROADMAP_ADVANCED_SKILLS
            else "Intermediate"
        )
        entry["estimated_hours"] = ROADMAP_HOURS.get(normalized, 20)
        entry["resource"] = FREE_LEARNING_RESOURCES.get(normalized)

    max_priority = max((entry["priority_weight"] for entry in entries.values()), default=0)
    steps = []
    for entry in entries.values():
        required_for = sorted(entry["required_for"])
        preferred_for = sorted(entry["preferred_for"])
        prerequisite_for = sorted(entry["prerequisite_for"])
        if entry["is_prerequisite"]:
            reason = "Suggested prerequisite for " + ", ".join(prerequisite_for) + "."
        elif required_for:
            reason = "Required by " + ", ".join(required_for) + " in the selected job data."
        else:
            reason = "Preferred by " + ", ".join(preferred_for) + " in the selected job data."
        steps.append({
            "skill": entry["skill"],
            "stage": entry["stage"],
            "status": entry["status"],
            "priority": round(100 * entry["priority_weight"] / max_priority) if max_priority else 0,
            "priority_weight": entry["priority_weight"],
            "required_for": required_for,
            "preferred_for": preferred_for,
            "prerequisite_for": prerequisite_for,
            "is_prerequisite": entry["is_prerequisite"],
            "reason": reason,
            "estimated_hours": entry["estimated_hours"],
            "resource": entry["resource"],
        })
    steps.sort(key=lambda step: (
        ("Beginner", "Intermediate", "Advanced").index(step["stage"]),
        -step["priority_weight"],
        step["skill"].casefold(),
    ))

    stages = {
        stage: [step for step in steps if step["stage"] == stage]
        for stage in ("Beginner", "Intermediate", "Advanced")
    }
    completed_count = sum(step["status"] == "completed" for step in steps)
    learning_count = sum(step["status"] == "learning" for step in steps)
    return {
        "role_options": [
            {
                "id": job["id"],
                "title": job["title"],
                "company": job["company"],
                "required": job["required"],
            }
            for job in engine.jobs
        ],
        "selected_job_ids": job_ids,
        "roles": roles,
        "steps": steps,
        "stages": stages,
        "stats": {
            "target_count": len(roles),
            "average_compatibility": round(
                sum(role["compatibility"] for role in roles) / len(roles)
            ) if roles else 0,
            "completed_count": completed_count,
            "learning_count": learning_count,
            "remaining_count": len(steps) - completed_count,
            "estimated_hours_remaining": sum(
                step["estimated_hours"] for step in steps
                if step["status"] != "completed"
            ),
        },
        "estimate_note": "Effort values are rough self-study estimates in focused hours, not guarantees.",
    }
