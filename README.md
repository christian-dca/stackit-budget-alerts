# STACKIT Budget Alerts

Automated daily budget monitoring for **STACKIT** projects using the **STACKIT Resource Manager API**, **Cost API v3**, **STACKIT MailOut (SMTP)**, and **GitHub Actions**.

Because STACKIT does not currently provide built-in budget alerts on project or folder level, this lightweight Python script checks the month-to-date (MTD) costs of all projects inside a specific folder and sends a summary alert email whenever a project exceeds its defined budget.

## Features

- Automatically discovers all projects located directly under a configured STACKIT folder (`STACKIT_ROOT_FOLDER_ID`).
- Queries daily month-to-date project costs via the STACKIT Cost API v3 (converts `totalCharge` from cents to EUR automatically).
- Supports a global default budget (`DEFAULT_BUDGET_EUR`) as well as individual per-project budgets (`TEAM_BUDGETS`).
- Sends a single summary email via **STACKIT MailOut (SMTP)** only when at least one project exceeds its limit.
- Zero server maintenance: runs on a daily schedule via **GitHub Actions** using `uv`.
- No hardcoded secrets or personal metadata in the repository.

## Project Structure

```text
stackit-budget-alerts/
├── .github/
│   └── workflows/
│       └── budget-alert.yml      # Daily GitHub Actions workflow (08:30 UTC)
├── .env.example                  # Template for local testing
├── .gitignore                    # Ignores key.json, .env, .venv, etc.
├── pyproject.toml                # Project dependencies for uv
├── README.md
├── stackit_budget_alert.py       # Main script
└── uv.lock                       # Locked dependency versions

```

## Prerequisites

### 1. STACKIT Service Account & IAM Roles

Create a dedicated **Service Account** (recommended: read-only) with a JSON key file (`key.json`) and assign the following roles:

| Scope | Role | Purpose |
| --- | --- | --- |
| Target Folder (`STACKIT_ROOT_FOLDER_ID`) | `resource-manager.viewer` (or `admin`) | List projects inside the folder |
| Organization / Customer Account | `cost-management.cost.reader` | Read project costs via Cost API v3 |

### 2. STACKIT MailOut

1. Enable **STACKIT MailOut** in your admin/operations project.
2. Add and verify a sending domain (e.g. a dedicated subdomain like `alert.example.com` so your main domain's SPF/DMARC records remain untouched).
3. Create an **Authorized Sender** for your verified domain and save the generated SMTP host, port, username, and password.

## Setup with GitHub Actions

1. Fork or clone this repository (make sure to **keep it private** if you ever intend to store non-secret identifiers in code, though with secrets only a public repo is safe too).
2. Go to **Settings → Secrets and variables → Actions → New repository secret** and configure the following secrets:

| Secret Name | Required | Description |
| --- | --- | --- |
| `STACKIT_SERVICE_ACCOUNT_KEY_JSON` | Yes | Full contents of your STACKIT service account `key.json` |
| `STACKIT_CUSTOMER_ACCOUNT_ID` | Yes | Your STACKIT Customer Account ID |
| `STACKIT_ROOT_FOLDER_ID` | Yes | Folder ID containing the projects to monitor |
| `MAILOUT_SMTP_SERVER` | Yes | STACKIT MailOut SMTP host |
| `MAILOUT_SMTP_USER` | Yes | MailOut Authorized Sender username |
| `MAILOUT_SMTP_PASS` | Yes | MailOut Authorized Sender password |
| `SENDER_EMAIL` | Yes | Verified sender address (e.g. `budget-alert@alert.example.com`) |
| `ADMIN_EMAIL` | Yes | Recipient email address for budget alerts |
| `TEAM_BUDGETS` | No | JSON string with custom limits per project name, e.g. `{"proj-a": 1200.0, "proj-b": 300.0}` |

3. Optionally set `DEFAULT_BUDGET_EUR` under **Settings → Secrets and variables → Actions → Variables** (defaults to `500.0`).
4. Navigate to the **Actions** tab, select **STACKIT Budget Alert**, and click **Run workflow** to verify everything works.

## Local Testing

1. Copy `.env.example` to `.env` and fill in your values (or export them in your shell).
2. Place your `key.json` in the project directory (already excluded via `.gitignore`).
3. Run the script using `uv`:
```bash
uv run --env-file .env stackit_budget_alert.py

```


To force a test email even when costs are low, temporarily set `DEFAULT_BUDGET_EUR=-1.0`.

## Notes on Cost Data Timing

STACKIT updates cost data **once daily retroactively after 07:30 UTC** (for the previous UTC day). Therefore, the included GitHub Actions workflow is scheduled for **08:30 UTC** (`30 8 * * *`).

* On the first day of a new month, no costs exist for the new billing period yet, so the API returns `404` which the script treats as `0.00 EUR`.
* GitHub pauses scheduled workflows in repositories with no commits for 60 days (you will receive a reminder email beforehand and can re-enable it with one click).

## Security Best Practices

* Never commit `key.json` or `.env` to Git.
* Use a dedicated read-only service account (`resource-manager.viewer` + `cost-management.cost.reader`) rather than reusing an admin/Terraform service account.
* If you previously committed any real IDs or email addresses, start from a fresh Git history before making the repository public.

## License

MIT

```

```