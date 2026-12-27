import json
import os
import smtplib
import time
import uuid
from datetime import datetime, timezone
from email.mime.text import MIMEText

import jwt
import requests


def get_required_env(name: str) -> str:
  """Reads a required environment variable or raises a ValueError."""
  value = os.getenv(name)
  if not value:
    raise ValueError(f"Missing required environment variable: {name}")
  return value


# --- CONFIGURATION (exclusively via environment variables / secrets) ---
CUSTOMER_ACCOUNT_ID = get_required_env("STACKIT_CUSTOMER_ACCOUNT_ID")
ROOT_FOLDER_ID = get_required_env("STACKIT_ROOT_FOLDER_ID")

DEFAULT_BUDGET_EUR = float(os.getenv("DEFAULT_BUDGET_EUR", "100.0"))
# Optional: Custom budgets per project name as a JSON string
# Example: '{"team-a": 1200.0, "team-b": 300.0}'
TEAM_BUDGETS = json.loads(os.getenv("TEAM_BUDGETS") or "{}")

# --- MAILOUT SMTP CONFIGURATION ---
SMTP_SERVER = get_required_env("MAILOUT_SMTP_SERVER")
SMTP_PORT = int(os.getenv("MAILOUT_SMTP_PORT", "25"))
SMTP_USERNAME = get_required_env("MAILOUT_SMTP_USER")
SMTP_PASSWORD = get_required_env("MAILOUT_SMTP_PASS")

SENDER_EMAIL = get_required_env("SENDER_EMAIL")
ADMIN_EMAIL = get_required_env("ADMIN_EMAIL")

# STACKIT API endpoints
RM_API_BASE = "https://resource-manager.api.stackit.cloud"
COST_API_BASE = "https://cost.api.stackit.cloud"


def load_key_data() -> dict:
  """Loads service account credentials from an env var or local key.json file."""
  key_json_str = os.getenv("STACKIT_SERVICE_ACCOUNT_KEY_JSON")
  if key_json_str:
    return json.loads(key_json_str)

  key_path = os.getenv("STACKIT_SERVICE_ACCOUNT_KEY_PATH", "./key.json")
  with open(key_path, "r", encoding="utf-8") as f:
    return json.load(f)


def get_access_token() -> str:
  """Creates a signed JWT from the service account key and exchanges it for an access token."""
  key_data = load_key_data()
  credentials = key_data["credentials"]
  token_url = credentials.get(
      "tokenUrl",
      "https://service-account.api.stackit.cloud/token",
  )

  now = int(time.time())
  payload = {
      "iss": credentials["iss"],
      "sub": credentials["sub"],
      "jti": str(uuid.uuid4()),
      "aud": credentials.get(
          "aud",
          "https://stackit-service-account-api.apps.01.cf.eu01.stackit.cloud",
      ),
      "iat": now,
      "exp": now + 600,
  }

  assertion = jwt.encode(
      payload,
      credentials["privateKey"],
      algorithm="RS512",
      headers={"kid": credentials["kid"]},
  )

  resp = requests.post(
      token_url,
      data={
          "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
          "assertion": assertion,
      },
      headers={"Content-Type": "application/x-www-form-urlencoded"},
      timeout=30,
  )
  resp.raise_for_status()
  return resp.json()["access_token"]


def get_projects_in_folder(folder_id: str, headers: dict) -> list[dict]:
  """Retrieves all projects located directly under STACKIT_ROOT_FOLDER_ID."""
  url = f"{RM_API_BASE}/v2/projects"
  params = {"containerParentId": folder_id}
  resp = requests.get(url, headers=headers, params=params, timeout=30)
  resp.raise_for_status()
  return resp.json().get("items", [])


def get_project_costs_mtd(
    project_id: str, start_date: str, end_date: str, headers: dict
) -> float:
  """Queries daily month-to-date project costs via the STACKIT Cost API v3."""
  url = f"{COST_API_BASE}/v3/costs/{CUSTOMER_ACCOUNT_ID}/projects/{project_id}"
  params = {
      "from": start_date,
      "to": end_date,
      "granularity": "daily",
  }
  resp = requests.get(url, headers=headers, params=params, timeout=30)

  # No costs recorded for this period -> return 0.0 EUR
  if resp.status_code == 404:
    return 0.0

  resp.raise_for_status()
  data = resp.json()

  # totalCharge is returned in cents -> divide by 100 to convert to EUR
  total_charge_cents = float(data.get("totalCharge", 0.0))
  return total_charge_cents / 100.0


def send_alert_email(
    exceeded_projects: list[dict],
    start_date: str,
    end_date: str,
):
  """Sends a summary alert email via the STACKIT MailOut SMTP endpoint."""
  lines = [
      "Hello Admin,",
      "",
      (
          f"During the current billing period ({start_date} to {end_date}), the"
          " following projects exceeded their defined budget:"
      ),
      "",
  ]
  for p in exceeded_projects:
    lines.append(
        f"- Project: {p['project_name']} ({p['project_id']})\n"
        f"  Current Costs: {p['cost']:.2f} EUR | Budget Limit:"
        f" {p['budget']:.2f} EUR"
    )

  msg = MIMEText("\n".join(lines), "plain", "utf-8")
  msg["Subject"] = (
      f"[STACKIT Budget Alert] {len(exceeded_projects)} project(s) over limit"
  )
  msg["From"] = SENDER_EMAIL
  msg["To"] = ADMIN_EMAIL

  with smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=30) as smtp:
    smtp.ehlo()
    smtp.starttls()
    smtp.ehlo()
    smtp.login(SMTP_USERNAME, SMTP_PASSWORD)
    smtp.sendmail(SENDER_EMAIL, [ADMIN_EMAIL], msg.as_string())


def main():
  access_token = get_access_token()
  headers = {
      "Authorization": f"Bearer {access_token}",
      "Accept": "application/json",
  }

  now = datetime.now(timezone.utc)
  start_date = now.strftime("%Y-%m-01")
  end_date = now.strftime("%Y-%m-%d")

  projects = get_projects_in_folder(ROOT_FOLDER_ID, headers)
  print(f"Projects found: {len(projects)}")

  exceeded_projects = []

  for project in projects:
    project_id = project.get("projectId") or project.get("containerId")
    project_name = project.get("name", project_id)
    budget_limit = float(TEAM_BUDGETS.get(project_name, DEFAULT_BUDGET_EUR))

    cost = get_project_costs_mtd(project_id, start_date, end_date, headers)
    print(f"{project_name}: {cost:.2f} EUR (Limit: {budget_limit:.2f} EUR)")

    if cost > budget_limit:
      exceeded_projects.append({
          "project_name": project_name,
          "project_id": project_id,
          "cost": cost,
          "budget": budget_limit,
      })

  if exceeded_projects:
    send_alert_email(exceeded_projects, start_date, end_date)
    print("Alert email sent via MailOut.")
  else:
    print("All projects are within budget.")


if __name__ == "__main__":
  main()