"""Domain services for job recommendation scoring and career roadmap planning."""
from services.recommender import Recommender, _norm

engine = Recommender()

__all__ = ["Recommender", "_norm", "engine"]
