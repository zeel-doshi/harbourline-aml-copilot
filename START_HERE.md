# Rebuild Harbourline

1. Open `Harbourline_Capstone_v08.html` for the capstone presentation and product context.
2. Read `docs/Harbourline_JTBD_Final.md` for workflow, role permissions and acceptance criteria. Use `docs/Harbourline_Architecture_Final.md` for the API, data model and controls.
3. Use `docs/Harbourline_Stitch_Prompt_Final.md` and the Stitch export under `design/` as visual references. Each screen has a PNG and an HTML mockup.
4. Use `docs/DEMO_WALKTHROUGH.md` and `docs/implementation/MASTER_CHECKLIST.md` to plan acceptance checks. `evaluation/` contains the measured live evaluation and blank timing worksheet.

The latest app uses FastAPI, SQLite, React and TypeScript with synthetic data. Start with the nine-role Quick Demo Login and live Gemini. Roles are selected by explicit click on a loopback server. Preserve record and team access checks, masked evidence, deterministic fallback, and human-only disposition. Configure a fresh Gemini key locally after implementing the app.

This reference pack contains the design and project records for rebuilding. Instructions referring to the original application source, test fixtures, or a local database describe files in that original project.
