# VCAP Intelligence – New Project

A clean V1 foundation for conversational project intelligence.

## Architecture
- FastAPI backend
- Streamlit frontend
- MySQL + SQLAlchemy
- Zulip message discovery/synchronization
- Gemini project-specific extraction
- Sender-directed review workflow with secure expiring tokens
- Project-scoped raw and analyzed tables

## Important implementation notes
1. Each project receives its own raw, analyzed, and relationship tables. Their local `id` columns start at 1 independently.
2. Original Zulip message IDs are stored separately and are unique within each project's raw table.
3. Shared tables manage projects, settings, review requests, review membership, and audit history.
4. Email retrieval depends on Zulip account permissions. The app attempts to map the original sender ID to the Zulip user record and uses the returned email only when present.
5. This is an executable V1 foundation. Configure credentials and test against your Zulip organization before production use. Do not expose API keys in the browser or commit `.env`.

## Setup (Windows PowerShell)
```powershell
cd vcap_intelligence
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```
Create the MySQL database:
```sql
CREATE DATABASE vcap_intelligence CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```
Set `DATABASE_URL` in `.env`.

Run backend:
```powershell
uvicorn backend.app.main:app --reload --port 8000
```
Run frontend in another terminal:
```powershell
streamlit run frontend/app.py
```
- API docs: http://localhost:8000/docs
- Streamlit: http://localhost:8501

## First-time workflow
1. Open Settings and save Zulip/Gemini/SMTP credentials.
2. Discover streams and topics.
3. Create a project and select industry.
4. Sync messages for the selected topic/date range.
5. Run AI analysis.
6. Review uncertain items using the emailed link or Verification Centre.
7. Use Project AI Chat and generate a date-based MoM.

## Security before deployment
Use HTTPS, rotate secrets, restrict admin access, configure SMTP sender/domain policies, back up MySQL, and add organization-level authentication/authorization. Review links are bearer-token links; anyone possessing an unexpired link can act, so keep them private and single-use.
