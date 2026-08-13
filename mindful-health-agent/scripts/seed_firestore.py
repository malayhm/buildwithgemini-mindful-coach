# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Seed script to populate Firestore database with initial wellness activities."""

import datetime
from google.cloud import firestore

# CRITICAL: Hardcoded project ID string (never use GOOGLE_CLOUD_PROJECT or google.auth.default())
PROJECT_ID = "qwiklabs-gcp-04-701f91741c49"

db = firestore.Client(project=PROJECT_ID)

SEED_ACTIVITIES = [
    {
        "activity_id": "activity-001",
        "title": "Mindful Morning Walk",
        "category": "Aerobic",
        "description": "A brisk 30-minute outdoor walk focusing on natural rhythm, posture, and deep breathing.",
        "target_duration_mins": 30,
        "calories_burned_est": 130,
        "difficulty": "Gentle",
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    },
    {
        "activity_id": "activity-002",
        "title": "Gentle Full-Body Yoga",
        "category": "Flexibility",
        "description": "Restorative stretching sequence designed to release muscle tension and improve mobility.",
        "target_duration_mins": 20,
        "calories_burned_est": 80,
        "difficulty": "Gentle",
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    },
    {
        "activity_id": "activity-003",
        "title": "High-Protein Vegetarian Meal Guide",
        "category": "Nutrition",
        "description": "Guide to preparing nutrient-dense plant-based meals rich in lentils, tofu, edamame, and quinoa.",
        "target_duration_mins": 45,
        "calories_burned_est": 0,
        "difficulty": "Easy",
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    },
    {
        "activity_id": "activity-004",
        "title": "Evening Box Breathing & Wind-Down",
        "category": "Mindfulness",
        "description": "Guided 4-count box breathing to activate the parasympathetic nervous system for restful sleep.",
        "target_duration_mins": 10,
        "calories_burned_est": 15,
        "difficulty": "Gentle",
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    },
]


def seed_database():
    collection_ref = db.collection("wellness_activities")
    print(f"Seeding 'wellness_activities' collection in project '{PROJECT_ID}'...")
    for item in SEED_ACTIVITIES:
        doc_ref = collection_ref.document(item["activity_id"])
        doc_ref.set(item)
        print(f"  ✓ Seeded: {item['activity_id']} - {item['title']}")
    print("Database seeding completed successfully.")


if __name__ == "__main__":
    seed_database()
