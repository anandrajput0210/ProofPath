from __future__ import annotations

import unittest

from sqlalchemy import create_engine, inspect, text

from app.database import Base, apply_pending_migrations


class DatabaseMigrationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")

    def tearDown(self):
        self.engine.dispose()

    def test_fresh_database_creates_schema_and_records_current_version(self):
        apply_pending_migrations(self.engine)
        apply_pending_migrations(self.engine)

        tables = set(inspect(self.engine).get_table_names())
        self.assertTrue(set(Base.metadata.tables).issubset(tables))
        self.assertIn("scholarship_sources", tables)
        self.assertIn("source_ingestion_records", tables)
        self.assertIn("scholarship_registry_evidence", tables)
        scholarship_columns = {column["name"] for column in inspect(self.engine).get_columns("scholarship_records")}
        self.assertIn("academic_year", scholarship_columns)
        requirement_columns = {column["name"] for column in inspect(self.engine).get_columns("scholarship_requirements")}
        self.assertIn("registry_evidence_id", requirement_columns)
        self.assertIn("parse_method", requirement_columns)
        self.assertIn("original_machine_operator", requirement_columns)
        self.assertIn("is_disabled", requirement_columns)
        self.assertIn("is_user_overridden", requirement_columns)
        self.assertIn("requirement_override_audits", tables)
        with self.engine.connect() as connection:
            versions = connection.execute(
                text("SELECT version FROM schema_migrations ORDER BY version")
            ).scalars().all()
        self.assertIn("last_seen_at", {column["name"] for column in inspect(self.engine).get_columns("user_sessions")})
        self.assertEqual(versions, [1, 2, 3, 4, 5, 6, 7])

    def test_legacy_database_preserves_projects_and_adds_grantly_schema_idempotently(self):
        with self.engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE research_projects ("
                "id VARCHAR(36) PRIMARY KEY, access_token_hash VARCHAR(64) NOT NULL, "
                "scholarship_name VARCHAR(200) NOT NULL, target_application_cycle VARCHAR(80), "
                "applicant_category VARCHAR(120), input_version INTEGER NOT NULL, "
                "latest_completed_run_id VARCHAR(36), created_at DATETIME NOT NULL, "
                "updated_at DATETIME NOT NULL)"
            )
            connection.exec_driver_sql("CREATE TABLE project_sources (id VARCHAR(36) PRIMARY KEY)")
            connection.exec_driver_sql(
                "INSERT INTO research_projects "
                "(id, access_token_hash, scholarship_name, input_version, created_at, updated_at) "
                "VALUES ('legacy-project', 'legacy-token-hash', 'Existing project', 1, "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )

        apply_pending_migrations(self.engine)
        apply_pending_migrations(self.engine)

        project_columns = {column["name"] for column in inspect(self.engine).get_columns("research_projects")}
        self.assertIn("owner_user_id", project_columns)
        tables = set(inspect(self.engine).get_table_names())
        self.assertTrue(set(Base.metadata.tables).issubset(tables))
        self.assertIn("scholarship_sources", tables)
        self.assertIn("source_ingestion_records", tables)
        self.assertIn("scholarship_registry_evidence", tables)
        requirement_columns = {column["name"] for column in inspect(self.engine).get_columns("scholarship_requirements")}
        session_columns = {column["name"] for column in inspect(self.engine).get_columns("user_sessions")}
        self.assertIn("parse_method", requirement_columns)
        self.assertIn("original_machine_operator", requirement_columns)
        self.assertIn("is_disabled", requirement_columns)
        self.assertIn("is_user_overridden", requirement_columns)
        self.assertIn("requirement_override_audits", tables)
        self.assertIn("last_seen_at", session_columns)
        with self.engine.connect() as connection:
            project = connection.execute(
                text("SELECT scholarship_name, owner_user_id FROM research_projects WHERE id = 'legacy-project'")
            ).one()
            versions = connection.execute(
                text("SELECT version FROM schema_migrations ORDER BY version")
            ).scalars().all()
        self.assertEqual(project, ("Existing project", None))
        self.assertEqual(versions, [1, 2, 3, 4, 5, 6, 7])


if __name__ == "__main__":
    unittest.main()
