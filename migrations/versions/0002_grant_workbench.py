"""grant binder workbench

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "call_versions",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("funder", sa.String(120), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("version_label", sa.String(60), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("published_on", sa.Date(), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deadline_tz", sa.String(48), nullable=False),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("supersedes_id", sa.String(40), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_call_versions_status", "call_versions", ["status"])

    op.create_table(
        "requirements",
        sa.Column("id", sa.String(24), primary_key=True),
        sa.Column("call_version_id", sa.String(40), sa.ForeignKey("call_versions.id"), nullable=False),
        sa.Column("code", sa.String(16), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("section", sa.String(80), nullable=False),
        sa.Column("requirement_type", sa.String(16), nullable=False),
        sa.Column("applies_to", sa.String(16), nullable=False),
        sa.Column("condition_key", sa.String(32), nullable=False),
        sa.Column("due_at", sa.Date(), nullable=True),
        sa.Column("owner", sa.String(80), nullable=False),
        sa.Column("source_quote", sa.Text(), nullable=False),
        sa.Column("source_location", sa.String(80), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("call_version_id", "code", name="uq_requirement_call_code"),
    )
    op.create_index("ix_requirements_call_version_id", "requirements", ["call_version_id"])

    op.create_table(
        "attachments",
        sa.Column("id", sa.String(24), primary_key=True),
        sa.Column("requirement_id", sa.String(24), sa.ForeignKey("requirements.id"), nullable=False),
        sa.Column("filename", sa.String(240), nullable=False),
        sa.Column("stored_path", sa.String(300), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("issued_at", sa.Date(), nullable=True),
        sa.Column("expires_at", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_attachments_requirement_id", "attachments", ["requirement_id"])

    op.create_table(
        "applications",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("call_version_id", sa.String(40), sa.ForeignKey("call_versions.id"), nullable=False),
        sa.Column("applicant_name", sa.String(160), nullable=False),
        sa.Column("applicant_type", sa.String(16), nullable=False),
        sa.Column("has_partner", sa.Boolean(), nullable=False),
        sa.Column("submission_channel", sa.String(16), nullable=False),
        sa.Column("target_submit_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_applications_call_version_id", "applications", ["call_version_id"])

    op.create_table(
        "requirement_confirmations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("application_id", sa.String(32), sa.ForeignKey("applications.id"), nullable=False),
        sa.Column("requirement_id", sa.String(24), sa.ForeignKey("requirements.id"), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("confirmed_by", sa.String(80), nullable=False),
        sa.Column("confirmed_at", sa.String(40), nullable=False),
        sa.Column("confirmed_version_id", sa.String(40), nullable=False),
        sa.UniqueConstraint("application_id", "requirement_id", name="uq_confirmation_app_req"),
    )
    op.create_index("ix_requirement_confirmations_application_id", "requirement_confirmations", ["application_id"])
    op.create_index("ix_requirement_confirmations_requirement_id", "requirement_confirmations", ["requirement_id"])

    op.create_table(
        "confirmation_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("application_id", sa.String(32), sa.ForeignKey("applications.id"), nullable=False),
        sa.Column("requirement_id", sa.String(24), sa.ForeignKey("requirements.id"), nullable=False),
        sa.Column("call_version_id", sa.String(40), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("actor", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_confirmation_events_application_id", "confirmation_events", ["application_id"])
    op.create_index("ix_confirmation_events_requirement_id", "confirmation_events", ["requirement_id"])

    op.create_table(
        "submission_checks",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("application_id", sa.String(32), sa.ForeignKey("applications.id"), nullable=False),
        sa.Column("call_version_id", sa.String(40), nullable=False),
        sa.Column("application_revision", sa.Integer(), nullable=False),
        sa.Column("checked_at", sa.String(40), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("counts", sa.JSON(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
    )
    op.create_index("ix_submission_checks_application_id", "submission_checks", ["application_id"])
    op.create_index("ix_submission_checks_call_version_id", "submission_checks", ["call_version_id"])

    op.create_table(
        "assistant_drafts",
        sa.Column("id", sa.String(24), primary_key=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("assistant_drafts")
    op.drop_index("ix_submission_checks_call_version_id", table_name="submission_checks")
    op.drop_index("ix_submission_checks_application_id", table_name="submission_checks")
    op.drop_table("submission_checks")
    op.drop_index("ix_confirmation_events_requirement_id", table_name="confirmation_events")
    op.drop_index("ix_confirmation_events_application_id", table_name="confirmation_events")
    op.drop_table("confirmation_events")
    op.drop_index("ix_requirement_confirmations_requirement_id", table_name="requirement_confirmations")
    op.drop_index("ix_requirement_confirmations_application_id", table_name="requirement_confirmations")
    op.drop_table("requirement_confirmations")
    op.drop_index("ix_applications_call_version_id", table_name="applications")
    op.drop_table("applications")
    op.drop_index("ix_attachments_requirement_id", table_name="attachments")
    op.drop_table("attachments")
    op.drop_index("ix_requirements_call_version_id", table_name="requirements")
    op.drop_table("requirements")
    op.drop_index("ix_call_versions_status", table_name="call_versions")
    op.drop_table("call_versions")
