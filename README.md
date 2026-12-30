# SnowGuardian

SnowGuardian is an open-source, AI-assisted Streamlit dashboard for Snowflake observability and optimization. It audits cost, storage waste, and governance, then presents a health score, findings, estimated savings, recommendations, and a downloadable PDF report.

SnowGuardian is a Streamlit dashboard for auditing Snowflake cost, storage waste, and governance. It runs eight read-only audit queries and presents an overall health score, findings, estimated savings, recommendations, and a downloadable PDF report.

## Features

- **Cost intelligence:** warehouse spend, idle warehouses, long-running queries, and spend spikes.
- **Waste detection:** unused tables and storage growth.
- **Governance checks:** grants and warehouses without auto-suspend.
- **AI guidance:** account-aware explanations and chat through Snowflake Cortex (when the account and role support it).
- **PDF report:** download the audit summary for sharing.

## Requirements

- Python 3.11 or newer
- A Snowflake account and a user authorized to read the account metadata and usage views queried by the app
- Snowflake Cortex access for the AI features

## Run locally

1. Clone the repository and move into its directory.
2. Create and activate a virtual environment.
3. Install dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

4. Start Streamlit:

   ```bash
   streamlit run app.py
   ```

5. Enter the Snowflake account identifier, username, password, and (optionally) a warehouse in the sidebar, then select **Run Audit**.

The app accepts connection details in the UI. Do not commit credentials, private keys, or other secrets. Use a least-privilege Snowflake identity appropriate for the metadata and usage views required by the audit. Review the SQL under `queries/` before granting access in a production account.

## Project layout

```text
app.py                 Main Streamlit application
components/            Chat and UI components
pages/                 Cost, waste, and governance pages
queries/               Snowflake audit SQL
services/              Snowflake connection, scoring, AI, and PDF services
requirements.txt       Python dependencies
```

## Configuration and troubleshooting

- Confirm that the Snowflake account identifier is entered in the format expected by your account, such as `xy12345.us-east-1`.
- If a query returns no results, check the account's data availability and the user's access to the relevant Snowflake metadata views.
- AI features require Snowflake Cortex to be available and enabled for the account and executing role; audits can still be reviewed without AI guidance.
- The dependency list is maintained in `requirements.txt`.

## Security note

This application runs SQL against the Snowflake account you provide. Inspect the audit SQL and test with an appropriately scoped account before using it in production. Never publish account credentials or secrets in source control.
