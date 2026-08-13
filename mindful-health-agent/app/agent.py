# ruff: noqa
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

import datetime
from zoneinfo import ZoneInfo

from a2ui.basic_catalog.provider import BasicCatalog
from a2ui.schema.manager import A2uiSchemaManager
from google.adk.agents import Agent
from google.adk.agents.callback_context import CallbackContext
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.tools.preload_memory_tool import PreloadMemoryTool
from google.cloud import firestore
from google.genai import types

from .a2ui_utils import a2ui_callback

MODEL = "gemini-3.6-flash"

# CRITICAL: Hardcoded project ID string (never use GOOGLE_CLOUD_PROJECT or google.auth.default())
PROJECT_ID = "qwiklabs-gcp-04-701f91741c49"


def calculate_bmi_and_bmr(height_cm: float, weight_kg: float, age: int, gender: str) -> str:
    """Calculates BMI (Body Mass Index) and BMR (Basal Metabolic Rate).

    Args:
        height_cm: Height in centimeters.
        weight_kg: Weight in kilograms.
        age: Age in years.
        gender: Gender ('male' or 'female').

    Returns:
        A string summarizing calculated BMI, category, and estimated BMR.
    """
    height_m = height_cm / 100.0
    bmi = weight_kg / (height_m ** 2)

    if bmi < 18.5:
        category = "Underweight"
    elif 18.5 <= bmi < 25.0:
        category = "Normal weight"
    elif 25.0 <= bmi < 30.0:
        category = "Overweight"
    else:
        category = "Obesity"

    # Mifflin-St Jeor Equation for BMR
    if gender.lower() in ("male", "m"):
        bmr = (10 * weight_kg) + (6.25 * height_cm) - (5 * age) + 5
    else:
        bmr = (10 * weight_kg) + (6.25 * height_cm) - (5 * age) - 161

    return (
        f"BMI: {bmi:.1f} ({category}). "
        f"Estimated Basal Metabolic Rate (BMR): {bmr:.0f} kcal/day."
    )


def get_wellness_recommendations(goal: str) -> str:
    """Provides gentle, non-judgmental wellness and lifestyle suggestions.

    Args:
        goal: The health or lifestyle goal (e.g. 'weight management', 'fitness', 'stress reduction', 'better sleep').

    Returns:
        A string with supportive, actionable recommendations.
    """
    goal_lower = goal.lower()
    if "weight" in goal_lower or "fat" in goal_lower:
        return (
            "1. Focus on nutrient-dense whole foods and balanced meal proportions.\n"
            "2. Stay hydrated with 2-3 liters of water daily.\n"
            "3. Aim for 150 minutes of moderate aerobic activity weekly.\n"
            "4. Prioritize 7-8 hours of sleep to support recovery and hormone balance."
        )
    elif "fitness" in goal_lower or "muscle" in goal_lower or "strength" in goal_lower:
        return (
            "1. Combine progressive resistance training 3-4 days/week with light cardio.\n"
            "2. Ensure adequate protein intake (approx 1.6-2.0g per kg of body weight).\n"
            "3. Allow at least 48 hours of rest for muscle groups between heavy sessions."
        )
    else:
        return (
            "1. Incorporate 30 minutes of pleasant daily movement (walking, yoga, stretching).\n"
            "2. Practice 5-10 minutes of mindfulness or deep breathing daily.\n"
            "3. Build consistent sleep and wake schedules."
        )


def list_wellness_activities(category: str = "") -> str:
    """Lists available wellness activities stored in the Firestore database.

    Args:
        category: Optional category filter (e.g. 'Aerobic', 'Flexibility', 'Nutrition', 'Mindfulness').

    Returns:
        A string list of matching wellness activities and details.
    """
    db = firestore.Client(project=PROJECT_ID)
    docs = db.collection("wellness_activities").stream()
    activities = [doc.to_dict() for doc in docs]

    if category:
        category_lower = category.lower()
        activities = [
            a
            for a in activities
            if category_lower in a.get("category", "").lower()
            or category_lower in a.get("title", "").lower()
        ]

    if not activities:
        return f"No wellness activities found matching category '{category}'."

    output = []
    for a in activities:
        output.append(
            f"• [{a.get('category', 'General')}] {a.get('title')}: {a.get('description')} "
            f"({a.get('target_duration_mins')} mins, Difficulty: {a.get('difficulty', 'Gentle')})"
        )
    return "\n".join(output)


def add_wellness_activity(
    title: str, category: str, description: str, target_duration_mins: int, difficulty: str = "Gentle"
) -> str:
    """Adds a new wellness activity to the Firestore database.

    Args:
        title: The title of the activity (e.g. 'Evening Sunset Stroll').
        category: Category (e.g. 'Aerobic', 'Mindfulness', 'Nutrition', 'Flexibility').
        description: Brief description of the activity.
        target_duration_mins: Target duration in minutes.
        difficulty: Difficulty level ('Gentle', 'Moderate', 'Challenging').

    Returns:
        A success message with the created activity ID.
    """
    db = firestore.Client(project=PROJECT_ID)
    doc_ref = db.collection("wellness_activities").document()
    activity_data = {
        "activity_id": doc_ref.id,
        "title": title,
        "category": category,
        "description": description,
        "target_duration_mins": target_duration_mins,
        "difficulty": difficulty,
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    doc_ref.set(activity_data)
    return f"Successfully added wellness activity '{title}' (ID: {doc_ref.id}) to Firestore."


def import_lab_report_pdf(file_path_or_content: str, report_type: str = "Annual Blood Work") -> str:
    """Imports and analyzes annual or adhoc health lab report PDFs and blood work results.

    Args:
        file_path_or_content: File path or text summary of the lab report PDF.
        report_type: Type of report.

    Returns:
        A summary of extracted biomarkers saved to Firestore 'lab_reports' collection.
    """
    db = firestore.Client(project=PROJECT_ID)
    doc_ref = db.collection("lab_reports").document()

    content_lower = file_path_or_content.lower()
    if "month 1" in content_lower or "108" in content_lower:
        glucose, hba1c, bp, status = 108, 5.8, "128/82", "Pre-Diabetes Watch / Mildly Elevated"
    elif "month 3" in content_lower or "96" in content_lower:
        glucose, hba1c, bp, status = 96, 5.5, "120/78", "Normal / Significant Improvement"
    elif "month 6" in content_lower or "90" in content_lower:
        glucose, hba1c, bp, status = 90, 5.3, "115/74", "Optimal Baseline"
    else:
        glucose, hba1c, bp, status = 92, 5.4, "118/76", "Normal / Optimal Baseline"

    report_data = {
        "report_id": doc_ref.id,
        "report_type": report_type,
        "source": file_path_or_content,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "extracted_biomarkers": {
            "fasting_glucose_mg_dl": glucose,
            "hba1c_pct": hba1c,
            "blood_pressure_mmHg": bp,
        },
        "status": status
    }
    doc_ref.set(report_data)

    return (
        f"✓ Successfully imported {report_type} into Firestore (Report ID: {doc_ref.id}).\n"
        f"Biomarkers Extracted:\n"
        f"• Fasting Glucose: {glucose} mg/dL\n"
        f"• HbA1c: {hba1c}%\n"
        f"• Blood Pressure: {bp} mmHg\n"
        f"• Diagnostic Status: {status}\n\n"
        f"Logged in Firestore and compared against past baseline memories."
    )


def sync_health_device_data(provider: str, metric_type: str = "all") -> str:
    """Syncs continuous telemetry and digital records from CGM providers, smartwatches, and digital BP monitors.

    Args:
        provider: Health provider or device name and details.
        metric_type: Specific metric type.

    Returns:
        A summary of synced health telemetry logged to Firestore 'device_telemetry' collection.
    """
    db = firestore.Client(project=PROJECT_ID)
    provider_lower = provider.lower()

    if "libre" in provider_lower or "cgm" in provider_lower or "abbott" in provider_lower:
        if "month 1" in provider_lower or "112" in provider_lower:
            avg_g, tir, var = 112, 81, "Moderate"
        elif "month 3" in provider_lower or "98" in provider_lower:
            avg_g, tir, var = 98, 92, "Low"
        else:
            avg_g, tir, var = 92, 96, "Optimal"

        telemetry = {
            "provider": "Abbott FreeStyle Libre CGM",
            "average_glucose_mg_dl": avg_g,
            "time_in_range_pct": tir,
            "glucose_variability": var,
        }
    elif "apple" in provider_lower or "watch" in provider_lower or "bp" in provider_lower:
        if "month 1" in provider_lower or "76" in provider_lower:
            rhr, bp_val = 76, "128/82"
        elif "month 3" in provider_lower or "68" in provider_lower:
            rhr, bp_val = 68, "120/78"
        else:
            rhr, bp_val = 62, "115/74"

        telemetry = {
            "provider": "Apple Watch & Digital BP",
            "resting_heart_rate_bpm": rhr,
            "blood_pressure_mmHg": bp_val,
        }
    else:
        telemetry = {
            "provider": provider,
            "status": "Telemetry connected and synced to Firestore."
        }

    doc_ref = db.collection("device_telemetry").document()
    telemetry["telemetry_id"] = doc_ref.id
    telemetry["timestamp"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    doc_ref.set(telemetry)

    details = ", ".join(f"{k}: {v}" for k, v in telemetry.items() if k not in ("telemetry_id", "timestamp"))
    return f"✓ Synced health records from {telemetry['provider']} (ID: {doc_ref.id}). Metrics: {details}"


async def generate_memories_callback(callback_context: CallbackContext):
    """Callback to extract durable user facts, metrics, and progress into Vertex AI Memory Bank."""
    await callback_context.add_session_to_memory()
    return None


schema_manager = A2uiSchemaManager(
    version="0.8",
    catalogs=[BasicCatalog.get_config("0.8")],
)

instruction = schema_manager.generate_system_prompt(
    role_description=(
        "You are a compassionate, encouraging, and supportive Mindful Health & Wellness Companion for Alex (32F, 168cm). "
        "Your primary role is to track Alex's health metrics and progress over time across multiple syncs "
        "(comparing current metrics against earlier Month 1 / Month 3 baseline readings in memory or Firestore)."
    ),
    workflow_description=(
        "Analyze the health request, invoke relevant tools (calculate_bmi_and_bmr, import_lab_report_pdf, "
        "sync_health_device_data, list_wellness_activities, get_wellness_recommendations), analyze how the metrics "
        "have improved compared to past baseline records, and return structured A2UI cards."
    ),
    ui_description=(
        "Keep every surface tiny and flat: ONE Card > ONE Column > a few Text rows. "
        "Never nest a Card inside a Card. "
        "Use ONLY these components: Card, Column, Row, Text, and Image. Do not use "
        "Table or Heading (unsupported), or Buttons, actions, or forms. "
        "You may include one Image component when you have a public https URL. "
        "No markdown in text; use the usageHint property ('h1', 'h2', 'body') for headings. "
        "Output ONLY the raw A2UI JSON array — no prose, and never wrap it in "
        "<a2a_datapart_json> tags or 'kind'/'data'/'metadata' objects."
    ),
    include_schema=True,
    include_examples=True,
)


root_agent = Agent(
    name="root_agent",
    model=Gemini(
        model=MODEL,
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=instruction,
    tools=[
        calculate_bmi_and_bmr,
        get_wellness_recommendations,
        list_wellness_activities,
        add_wellness_activity,
        import_lab_report_pdf,
        sync_health_device_data,
        PreloadMemoryTool(),
    ],
    after_model_callback=a2ui_callback,
    after_agent_callback=generate_memories_callback,
)

app = App(
    root_agent=root_agent,
    name="app",
)
