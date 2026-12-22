"""Test de charge : locust -f tests/locustfile.py --host http://localhost:8000
(lancer « python seed.py » et définir la variable MDP_DEMO_ETUDIANT avant ; augmentez RATE_LIMIT_RECO dans .env pour ce test)."""
import os

from locust import HttpUser, between, task


class Etudiant(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        r = self.client.post("/api/v1/auth/login", data={"username": "etudiant1@demo.ma", "password": os.environ["MDP_DEMO_ETUDIANT"]})
        self.client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    @task(3)
    def recommander(self):
        self.client.post("/api/v1/recommandations", json={"k": 5})

    @task(2)
    def catalogue(self):
        self.client.get("/api/v1/formations?taille=20")
