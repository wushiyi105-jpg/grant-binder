"""SQLite adapter for the Grant Binder application workbench."""

from __future__ import annotations

import hashlib
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    delete,
    func,
    inspect,
    select,
    update,
)
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from grant_binder.domain.completeness import (
    DEFAULT_TZ,
    DomainError,
    NotFound,
    RevisionConflict,
    as_date,
    as_datetime,
    evaluate,
    version_diff,
)

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("GRANT_BINDER_DB", str(ROOT / "data" / "grant-binder.db")))
ATTACHMENT_DIR = Path(os.getenv("GRANT_BINDER_ATTACHMENTS", str(ROOT / "data" / "attachments")))
SEED_ATTACHMENT_DIR = ROOT / "seed" / "attachments"
ALLOWED_SUFFIXES = {".pdf", ".docx", ".xlsx", ".jpg", ".jpeg", ".png", ".txt", ".md"}
MAX_ATTACHMENT = 5 * 1024 * 1024


class Base(DeclarativeBase):
    pass


class Record(Base):
    """v0.1.1 通用记录表，迁移后仍可读取旧记录。"""

    __tablename__ = "records"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    kind: Mapped[str] = mapped_column(String(48), index=True)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    fields: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class CallVersion(Base):
    __tablename__ = "call_versions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    funder: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    version_label: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    published_on: Mapped[date] = mapped_column(Date, nullable=False)
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    deadline_tz: Mapped[str] = mapped_column(String(48), default=DEFAULT_TZ)
    source_text: Mapped[str] = mapped_column(Text, default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    supersedes_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Requirement(Base):
    __tablename__ = "requirements"
    __table_args__ = (UniqueConstraint("call_version_id", "code", name="uq_requirement_call_code"),)
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    call_version_id: Mapped[str] = mapped_column(ForeignKey("call_versions.id"), index=True)
    code: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    section: Mapped[str] = mapped_column(String(80), nullable=False)
    requirement_type: Mapped[str] = mapped_column(String(16), default="required")
    applies_to: Mapped[str] = mapped_column(String(16), default="all")
    condition_key: Mapped[str] = mapped_column(String(32), default="")
    due_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    owner: Mapped[str] = mapped_column(String(80), default="")
    source_quote: Mapped[str] = mapped_column(Text, default="")
    source_location: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(16), default="confirmed")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Attachment(Base):
    __tablename__ = "attachments"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id"), index=True)
    filename: Mapped[str] = mapped_column(String(240), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(300), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    issued_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Application(Base):
    __tablename__ = "applications"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    call_version_id: Mapped[str] = mapped_column(ForeignKey("call_versions.id"), index=True)
    applicant_name: Mapped[str] = mapped_column(String(160), nullable=False)
    applicant_type: Mapped[str] = mapped_column(String(16), default="first_time")
    has_partner: Mapped[bool] = mapped_column(Boolean, default=False)
    submission_channel: Mapped[str] = mapped_column(String(16), default="online")
    target_submit_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="preparing")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class RequirementConfirmation(Base):
    __tablename__ = "requirement_confirmations"
    __table_args__ = (UniqueConstraint("application_id", "requirement_id", name="uq_confirmation_app_req"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id"), index=True)
    state: Mapped[str] = mapped_column(String(16), default="open")
    note: Mapped[str] = mapped_column(Text, default="")
    confirmed_by: Mapped[str] = mapped_column(String(80), default="")
    confirmed_at: Mapped[str] = mapped_column(String(40), default="")
    confirmed_version_id: Mapped[str] = mapped_column(String(40), default="")


class ConfirmationEvent(Base):
    __tablename__ = "confirmation_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id"), index=True)
    call_version_id: Mapped[str] = mapped_column(String(40), default="")
    state: Mapped[str] = mapped_column(String(16), default="open")
    note: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class SubmissionCheck(Base):
    __tablename__ = "submission_checks"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    call_version_id: Mapped[str] = mapped_column(String(40), index=True)
    application_revision: Mapped[int] = mapped_column(Integer, default=1)
    checked_at: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(16), default="partial")
    summary: Mapped[str] = mapped_column(Text, default="")
    counts: Mapped[dict[str, int]] = mapped_column(JSON, default=dict)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class AssistantDraft(Base):
    __tablename__ = "assistant_drafts"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class GrantReview(Base):
    __tablename__ = "grant_reviews"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    application_revision: Mapped[int] = mapped_column(Integer, default=1)
    check_id: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(16), default="blocked")
    severity: Mapped[str] = mapped_column(String(12), default="high")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    memo_title: Mapped[str] = mapped_column(String(200), default="")
    memo_body: Mapped[str] = mapped_column(Text, default="")
    memo_revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


DB_PATH.parent.mkdir(parents=True, exist_ok=True)
ATTACHMENT_DIR.mkdir(parents=True, exist_ok=True)
engine = create_engine(f"sqlite:///{DB_PATH}", future=True, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def _as_dict(obj: Any) -> dict[str, Any]:
    return {column.name: getattr(obj, column.name) for column in obj.__table__.columns}


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "")


def _jsonable(value: Any) -> Any:
    """快照写入 SQLite JSON 前统一去掉 datetime。"""
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def init_db() -> None:
    """空库、v0.1.1 旧库和当前库都从 Alembic 正式入口升级。"""
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{DB_PATH}")
    tables = set(inspect(engine).get_table_names())
    if not tables:
        command.upgrade(cfg, "head")
    elif "alembic_version" not in tables:
        if "records" in tables:
            command.stamp(cfg, "0001")
        command.upgrade(cfg, "head")
    else:
        command.upgrade(cfg, "head")
    seed_database()


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def resolve_path(stored_path: str) -> Path:
    path = Path(stored_path)
    return path if path.is_absolute() else ROOT / path


def load_attachment_bytes(attachment: dict[str, Any]) -> bytes:
    path = resolve_path(str(attachment.get("stored_path") or ""))
    try:
        return path.read_bytes()
    except OSError as exc:
        raise NotFound(f"附件原文件未找到：{attachment.get('filename', '')}") from exc


def _call_dict(row: CallVersion) -> dict[str, Any]:
    data = _as_dict(row)
    data["published_on"] = _iso(row.published_on)
    data["deadline_at"] = _iso(row.deadline_at)
    return data


def _req_dict(row: Requirement) -> dict[str, Any]:
    data = _as_dict(row)
    data["due_at"] = _iso(row.due_at)
    return data


def _att_dict(row: Attachment) -> dict[str, Any]:
    data = _as_dict(row)
    data["issued_at"] = _iso(row.issued_at)
    data["expires_at"] = _iso(row.expires_at)
    data["created_at"] = _iso(row.created_at)
    return data


def _app_dict(row: Application) -> dict[str, Any]:
    data = _as_dict(row)
    data["target_submit_at"] = _iso(row.target_submit_at)
    return data


def _conf_dict(row: RequirementConfirmation) -> dict[str, Any]:
    return _as_dict(row)


def _check_dict(row: SubmissionCheck) -> dict[str, Any]:
    data = _as_dict(row)
    data["snapshot"] = row.snapshot or {}
    data["counts"] = row.counts or {}
    return data


def _review_dict(row: GrantReview) -> dict[str, Any]:
    data = _as_dict(row)
    data["payload"] = row.payload or {}
    data["created_at"] = _iso(row.created_at)
    data["updated_at"] = _iso(row.updated_at)
    return data


def _seed_file(name: str) -> bytes:
    return (SEED_ATTACHMENT_DIR / name).read_bytes()


def _seed_attachment(
    session: Session,
    attachment_id: str,
    req_id: str,
    filename: str,
    seed_name: str,
    *,
    verified: bool = True,
    expires_at: date | None = None,
    note: str = "",
) -> None:
    content = _seed_file(seed_name)
    session.add(
        Attachment(
            id=attachment_id,
            requirement_id=req_id,
            filename=filename,
            stored_path=f"seed/attachments/{seed_name}",
            content_type="text/plain; charset=utf-8",
            size_bytes=len(content),
            sha256=_sha(content),
            verified=verified,
            expires_at=expires_at,
            note=note,
        )
    )


def seed_database() -> None:
    """首次启动写入两版通知、一个申请档案和可打开的真实附件。"""
    with SessionLocal.begin() as db:
        if db.scalar(select(func.count()).select_from(CallVersion)):
            return

        v1 = CallVersion(
            id="CALL-MICRO-2027-V1",
            funder="滨江市社区文化基金会",
            title="2027 社区文化微光计划",
            version_label="通知 v1 · 初次发布",
            status="superseded",
            published_on=date(2026, 11, 1),
            deadline_at=datetime(2026, 12, 20, 17, 0, tzinfo=__import__("zoneinfo").ZoneInfo(DEFAULT_TZ)),
            deadline_tz=DEFAULT_TZ,
            source_text=(
                "滨江市社区文化基金会 2027 年度社区文化微光计划申报通知（v1）。\n"
                "一、申报主体：在本市登记满一年的社区文化类社会组织。\n"
                "二、截止时间：2026 年 12 月 20 日 17:00（北京时间）。\n"
                "三、提交材料：主体资格证明、上年度活动报告、项目计划书、预算明细。\n"
                "四、首次申请者另交首次申请声明；有合作单位的另交合作意向书。\n"
                "五、材料通过线上申报系统提交，逾期不予受理。\n"
            ),
            revision=1,
        )
        v2 = CallVersion(
            id="CALL-MICRO-2027-V2",
            funder="滨江市社区文化基金会",
            title="2027 社区文化微光计划",
            version_label="通知 v2 · 延长截止并补充场地证明",
            status="active",
            published_on=date(2026, 11, 18),
            deadline_at=datetime(2026, 12, 22, 17, 0, tzinfo=__import__("zoneinfo").ZoneInfo(DEFAULT_TZ)),
            deadline_tz=DEFAULT_TZ,
            source_text=(
                "滨江市社区文化基金会 2027 年度社区文化微光计划申报通知（修订版 v2）。\n"
                "一、申报主体：在本市登记满一年的社区文化类社会组织；首次申请与续期申请分别标注。\n"
                "二、截止时间：2026 年 12 月 22 日 17:00（北京时间，UTC+8）。\n"
                "三、必备材料：主体资格证明、上年度活动报告（含决算）、项目计划书、预算明细。\n"
                "四、场地使用证明：需覆盖本次项目执行期；自有场地提交产权证明，租赁场地提交租期覆盖声明。\n"
                "五、首次申请者另交首次申请声明；有合作单位的另交合作意向书；活动照片为可选项。\n"
                "六、所有材料按线上系统目录编号上传，文件名为「材料编号_材料名称」。\n"
            ),
            revision=2,
            supersedes_id=v1.id,
        )
        db.add_all([v1, v2])
        db.flush()

        common = [
            dict(
                code="A01",
                title="主体资格证明",
                section="资格材料",
                requirement_type="required",
                applies_to="all",
                condition_key="",
                due_at=date(2026, 12, 15),
                owner="林岚",
                source_quote="申报主体：在本市登记满一年的社区文化类社会组织。",
                source_location="通知 v2 · 第一条",
                status="confirmed",
                revision=2,
            ),
            dict(
                code="A02",
                title="上年度活动报告",
                section="运营材料",
                requirement_type="required",
                applies_to="all",
                condition_key="",
                due_at=date(2026, 12, 16),
                owner="周沐",
                source_quote="必备材料：……上年度活动报告（含决算）……",
                source_location="通知 v2 · 第三条",
                status="confirmed",
                revision=2,
            ),
            dict(
                code="A03",
                title="项目计划书",
                section="项目材料",
                requirement_type="required",
                applies_to="all",
                condition_key="",
                due_at=date(2026, 12, 18),
                owner="林岚",
                source_quote="必备材料：……项目计划书……",
                source_location="通知 v2 · 第三条",
                status="confirmed",
                revision=2,
            ),
            dict(
                code="A04",
                title="预算明细",
                section="财务材料",
                requirement_type="required",
                applies_to="all",
                condition_key="",
                due_at=date(2026, 12, 17),
                owner="陈禾",
                source_quote="必备材料：……预算明细。",
                source_location="通知 v2 · 第三条",
                status="confirmed",
                revision=2,
            ),
            dict(
                code="A05",
                title="首次申请声明",
                section="资格材料",
                requirement_type="conditional",
                applies_to="first_time",
                condition_key="first_time",
                due_at=date(2026, 12, 15),
                owner="林岚",
                source_quote="首次申请者另交首次申请声明。",
                source_location="通知 v2 · 第五条",
                status="confirmed",
                revision=1,
            ),
            dict(
                code="A06",
                title="合作单位意向书",
                section="合作材料",
                requirement_type="conditional",
                applies_to="has_partner",
                condition_key="has_partner",
                due_at=date(2026, 12, 19),
                owner="周沐",
                source_quote="有合作单位的另交合作意向书。",
                source_location="通知 v2 · 第五条",
                status="confirmed",
                revision=2,
            ),
            dict(
                code="A07",
                title="场地使用证明",
                section="项目材料",
                requirement_type="required",
                applies_to="all",
                condition_key="",
                due_at=date(2026, 12, 18),
                owner="",
                source_quote="场地使用证明：需覆盖本次项目执行期；自有场地提交产权证明，租赁场地提交租期覆盖声明。",
                source_location="通知 v2 · 第四条",
                status="confirmed",
                revision=2,
            ),
            dict(
                code="A08",
                title="活动照片（可选）",
                section="展示材料",
                requirement_type="optional",
                applies_to="all",
                condition_key="",
                due_at=date(2026, 12, 20),
                owner="陈禾",
                source_quote="活动照片为可选项。",
                source_location="通知 v2 · 第五条",
                status="confirmed",
                revision=1,
            ),
        ]
        for index, spec in enumerate(common, 1):
            db.add(Requirement(id=f"REQ-{spec['code']}", call_version_id=v2.id, **spec))
            # v1 only had the six core requirements; A02's deadline changed in v2.
            if spec["code"] not in ("A07", "A08"):
                old = dict(spec)
                old["revision"] = 1
                if spec["code"] == "A02":
                    old["due_at"] = date(2026, 12, 18)
                    old["title"] = "上年度活动报告"
                db.add(Requirement(id=f"REQ-{old['code']}-V1", call_version_id=v1.id, **old))
        db.flush()

        _seed_attachment(db, "ATT-001", "REQ-A01", "01_主体资格证明_民办非企业登记证书.txt", "A01_主体资格证明.txt")
        _seed_attachment(db, "ATT-002", "REQ-A02", "02_上年度活动报告_2026.txt", "A02_上年度活动报告.txt")
        _seed_attachment(db, "ATT-003", "REQ-A03", "03_项目计划书_微光夜读.txt", "A03_项目计划书.txt")
        _seed_attachment(db, "ATT-004", "REQ-A05", "05_首次申请声明.txt", "A05_首次申请声明.txt")
        _seed_attachment(
            db,
            "ATT-005",
            "REQ-A07",
            "07_场地使用证明_滨江馆.txt",
            "A07_场地使用证明.txt",
            verified=True,
            expires_at=date(2026, 12, 19),
            note="租期到 2026-12-19，早于计划提交日；需补租期覆盖声明。",
        )

        app = Application(
            id="APP-MICRO-2027",
            call_version_id=v2.id,
            applicant_name="微光阅读社",
            applicant_type="first_time",
            has_partner=True,
            submission_channel="online",
            target_submit_at=datetime(2026, 12, 20, 15, 0, tzinfo=__import__("zoneinfo").ZoneInfo(DEFAULT_TZ)),
            status="preparing",
            revision=2,
            notes="先按 v2 目录补齐预算和合作意向书；场地证明需补租期覆盖声明。",
        )
        db.add(app)
        db.flush()
        confirmations = [
            ("REQ-A01", "林岚", "2026-11-20T14:10:00+08:00", "主体资格证明已核对原件。"),
            ("REQ-A02", "周沐", "2026-11-19T11:30:00+08:00", "v1 时确认过上年度报告；v2 加了决算要求。"),
            ("REQ-A03", "林岚", "2026-11-21T09:20:00+08:00", "项目计划书版本与预算口径一致。"),
            ("REQ-A05", "林岚", "2026-11-22T16:05:00+08:00", "首次申请声明已签字。"),
        ]
        for index, (req_id, actor, at, note) in enumerate(confirmations, 1):
            db.add(
                RequirementConfirmation(
                    application_id=app.id,
                    requirement_id=req_id,
                    state="confirmed",
                    note=note,
                    confirmed_by=actor,
                    confirmed_at=at,
                    confirmed_version_id=v1.id,
                )
            )
            db.add(
                ConfirmationEvent(
                    application_id=app.id,
                    requirement_id=req_id,
                    call_version_id=v1.id,
                    state="confirmed",
                    note=note,
                    actor=actor,
                )
            )
        db.flush()

        snapshot = _snapshot_for_session(
            db, app, as_of=datetime(2026, 11, 30, 10, 30, tzinfo=__import__("zoneinfo").ZoneInfo(DEFAULT_TZ))
        )
        db.add(
            SubmissionCheck(
                id="CHK-MICRO-2027-R2",
                application_id=app.id,
                call_version_id=v2.id,
                application_revision=2,
                checked_at="2026-11-30T10:30:00+08:00",
                status="ready" if snapshot["ready"] else "partial",
                summary=snapshot["summary"],
                counts=snapshot["counts"],
                snapshot=snapshot,
            )
        )
        # The stored check is the frozen r2 snapshot; the live application is already r3.
        app.revision = 3


def reset_database() -> None:
    """测试与演示用：清空业务表和旧 records 后重新种子。"""
    with SessionLocal.begin() as db:
        for model in (
            Record,
            ConfirmationEvent,
            RequirementConfirmation,
            SubmissionCheck,
            GrantReview,
            AssistantDraft,
            Attachment,
            Application,
            Requirement,
            CallVersion,
        ):
            db.execute(delete(model))
    seed_database()


def _snapshot_for_session(
    db: Session,
    application: Application,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    call = db.get(CallVersion, application.call_version_id)
    if call is None:
        raise NotFound("申请绑定的通知版本不存在")
    requirements = db.scalars(
        select(Requirement).where(Requirement.call_version_id == application.call_version_id).order_by(Requirement.code)
    ).all()
    attachments = db.scalars(
        select(Attachment).where(Attachment.requirement_id.in_([r.id for r in requirements]))
    ).all()
    confirmations = db.scalars(
        select(RequirementConfirmation).where(RequirementConfirmation.application_id == application.id)
    ).all()
    old_call = (
        db.scalars(select(CallVersion).where(CallVersion.id == call.supersedes_id)).first()
        if call.supersedes_id
        else None
    )
    stale_ids: set[str] = set()
    if old_call:
        old_reqs = db.scalars(select(Requirement).where(Requirement.call_version_id == old_call.id)).all()
        diff = version_diff(
            _call_dict(old_call),
            _call_dict(call),
            [_req_dict(r) for r in old_reqs],
            [_req_dict(r) for r in requirements],
        )
        stale_ids = set(diff["affected_ids"])
    result = evaluate(
        _app_dict(application),
        _call_dict(call),
        [_req_dict(r) for r in requirements],
        [_att_dict(a) for a in attachments],
        [_conf_dict(c) for c in confirmations],
        as_of=as_of,
        stale_ids=stale_ids,
    )
    result["application"] = _app_dict(application)
    result["call"] = _call_dict(call)
    return _jsonable(result)


def snapshot(application_id: str = "", as_of: datetime | None = None) -> dict[str, Any]:
    with SessionLocal() as db:
        if application_id:
            app = db.get(Application, application_id)
        else:
            app = db.scalars(select(Application).order_by(Application.id)).first()
        if app is None:
            raise NotFound("还没有申请档案")
        return _snapshot_for_session(db, app, as_of)


def calls() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(select(CallVersion).order_by(CallVersion.published_on.desc(), CallVersion.id)).all()
        return [_call_dict(row) for row in rows]


def call(call_id: str) -> dict[str, Any]:
    with SessionLocal() as db:
        row = db.get(CallVersion, call_id)
        if row is None:
            raise NotFound("通知版本不存在")
        data = _call_dict(row)
        data["requirements"] = [
            _req_dict(r)
            for r in db.scalars(
                select(Requirement).where(Requirement.call_version_id == call_id).order_by(Requirement.code)
            ).all()
        ]
        return data


def requirements(call_id: str | None = None) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        query = select(Requirement).order_by(Requirement.code)
        if call_id:
            query = query.where(Requirement.call_version_id == call_id)
        return [_req_dict(row) for row in db.scalars(query).all()]


def requirement(req_id: str) -> dict[str, Any]:
    with SessionLocal() as db:
        row = db.get(Requirement, req_id)
        if row is None:
            raise NotFound("申报条款不存在")
        return _req_dict(row)


def attachments(requirement_id: str | None = None) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        query = select(Attachment).order_by(Attachment.created_at.desc())
        if requirement_id:
            query = query.where(Attachment.requirement_id == requirement_id)
        return [_att_dict(row) for row in db.scalars(query).all()]


def attachment(attachment_id: str) -> dict[str, Any]:
    with SessionLocal() as db:
        row = db.get(Attachment, attachment_id)
        if row is None:
            raise NotFound("附件不存在")
        return _att_dict(row)


def applications() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        return [_app_dict(row) for row in db.scalars(select(Application).order_by(Application.id)).all()]


def application(app_id: str = "") -> dict[str, Any]:
    with SessionLocal() as db:
        row = (
            db.get(Application, app_id) if app_id else db.scalars(select(Application).order_by(Application.id)).first()
        )
        if row is None:
            raise NotFound("申请档案不存在")
        return _app_dict(row)


def confirmations(application_id: str) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(
            select(RequirementConfirmation).where(RequirementConfirmation.application_id == application_id)
        ).all()
        return [_conf_dict(row) for row in rows]


def confirmation_events(application_id: str, limit: int = 30) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(
            select(ConfirmationEvent)
            .where(ConfirmationEvent.application_id == application_id)
            .order_by(ConfirmationEvent.created_at.desc())
            .limit(limit)
        ).all()
        return [{**_as_dict(row), "created_at": _iso(row.created_at)} for row in rows]


def update_application(app_id: str, base_revision: int, payload: dict[str, Any]) -> dict[str, Any]:
    with SessionLocal.begin() as db:
        row = db.get(Application, app_id)
        if row is None:
            raise NotFound("申请档案不存在")
        if row.revision != int(base_revision):
            raise RevisionConflict("这份申请已在另一个页面更新，请刷新后再保存。", row.revision)
        applicant_type = str(payload.get("applicant_type") or "first_time")
        if applicant_type not in ("first_time", "renewal"):
            raise DomainError("申请类型只能是首次申请或续期申请")
        channel = str(payload.get("submission_channel") or "online")
        if channel not in ("online", "email", "in_person"):
            raise DomainError("提交渠道不在允许范围")
        target_raw = str(payload.get("target_submit_at") or "")
        try:
            target = as_datetime(target_raw)
        except DomainError as exc:
            raise DomainError("计划提交时间格式应为 YYYY-MM-DDTHH:MM") from exc
        row.applicant_name = str(payload.get("applicant_name") or "").strip()[:160] or row.applicant_name
        row.applicant_type = applicant_type
        row.has_partner = bool(payload.get("has_partner"))
        row.submission_channel = channel
        row.target_submit_at = target
        row.notes = str(payload.get("notes") or "")[:2000]
        row.revision += 1
        row.updated_at = datetime.now(timezone.utc)
        result = _app_dict(row)
    return result


def update_requirement_owner(req_id: str, base_revision: int, owner: str) -> dict[str, Any]:
    with SessionLocal.begin() as db:
        row = db.get(Requirement, req_id)
        if row is None:
            raise NotFound("申报条款不存在")
        if row.revision != int(base_revision):
            raise RevisionConflict("这条条款已在另一个页面更新，请刷新后再保存。", row.revision)
        row.owner = owner.strip()[:80]
        row.revision += 1
        row.updated_at = datetime.now(timezone.utc)
        return _req_dict(row)


def save_confirmation(
    app_id: str, req_id: str, state: str, note: str, actor: str, base_revision: int
) -> dict[str, Any]:
    with SessionLocal.begin() as db:
        app = db.get(Application, app_id)
        if app is None:
            raise NotFound("申请档案不存在")
        if app.revision != int(base_revision):
            raise RevisionConflict("申请档案已被更新，确认前请刷新。", app.revision)
        req = db.get(Requirement, req_id)
        if req is None or req.call_version_id != app.call_version_id:
            raise NotFound("条款不属于这份申请的通知版本")
        if state not in ("confirmed", "waived", "open"):
            raise DomainError("确认状态不在允许范围")
        if state == "waived" and req.requirement_type == "required":
            raise DomainError("必备材料不能标记豁免，请补齐或登记待核实")
        row = db.scalars(
            select(RequirementConfirmation).where(
                RequirementConfirmation.application_id == app.id,
                RequirementConfirmation.requirement_id == req_id,
            )
        ).first()
        if row is None:
            row = RequirementConfirmation(application_id=app.id, requirement_id=req_id)
            db.add(row)
        row.state = state
        row.note = note.strip()[:2000]
        row.confirmed_by = actor.strip()[:80] or "本机用户"
        row.confirmed_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        row.confirmed_version_id = app.call_version_id
        db.add(
            ConfirmationEvent(
                application_id=app.id,
                requirement_id=req_id,
                call_version_id=app.call_version_id,
                state=state,
                note=row.note,
                actor=row.confirmed_by,
            )
        )
        app.revision += 1
        app.updated_at = datetime.now(timezone.utc)
        return {"state": state, "application_revision": app.revision}


def save_attachment(
    req_id: str, filename: str, content: bytes, content_type: str = "", note: str = ""
) -> dict[str, Any]:
    if not content:
        raise DomainError("上传文件为空")
    if len(content) > MAX_ATTACHMENT:
        raise DomainError("附件超过 5 MB；请压缩或拆分后再上传")
    safe = re.sub(r'[\\/:*?"<>|\r\n]+', "_", Path(filename or "attachment").name).strip() or "attachment"
    suffix = Path(safe).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise DomainError(f"不支持的文件类型：{suffix or '无扩展名'}")
    with SessionLocal.begin() as db:
        req = db.get(Requirement, req_id)
        if req is None:
            raise NotFound("申报条款不存在")
        token = uuid4().hex[:20]
        target = ATTACHMENT_DIR / f"{token}_{safe}"
        target.write_bytes(content)
        row = Attachment(
            id=f"ATT-{uuid4().hex[:10].upper()}",
            requirement_id=req_id,
            filename=safe,
            stored_path=str(target.relative_to(ROOT)) if target.is_relative_to(ROOT) else str(target),
            content_type=content_type or "application/octet-stream",
            size_bytes=len(content),
            sha256=_sha(content),
            verified=False,
            note=note.strip()[:500],
        )
        db.add(row)
        db.flush()
        return _att_dict(row)


def verify_attachment(attachment_id: str, verified: bool = True, note: str = "") -> dict[str, Any]:
    with SessionLocal.begin() as db:
        row = db.get(Attachment, attachment_id)
        if row is None:
            raise NotFound("附件不存在")
        row.verified = verified
        if note:
            row.note = note[:500]
        return _att_dict(row)


def create_check(application_id: str = "", as_of: datetime | None = None) -> dict[str, Any]:
    with SessionLocal.begin() as db:
        app = (
            db.get(Application, application_id)
            if application_id
            else db.scalars(select(Application).order_by(Application.id)).first()
        )
        if app is None:
            raise NotFound("还没有申请档案")
        snap = _snapshot_for_session(db, app, as_of=as_of)
        check_id = f"CHK-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid4().hex[:4].upper()}"
        checked_at = (
            datetime.now(timezone.utc)
            .astimezone(__import__("zoneinfo").ZoneInfo(DEFAULT_TZ))
            .replace(microsecond=0)
            .isoformat()
        )
        row = SubmissionCheck(
            id=check_id,
            application_id=app.id,
            call_version_id=app.call_version_id,
            application_revision=app.revision,
            checked_at=checked_at,
            status="ready" if snap["ready"] else "partial",
            summary=snap["summary"],
            counts=snap["counts"],
            snapshot=snap,
        )
        db.add(row)
        return _check_dict(row)


def checks(limit: int = 30) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(select(SubmissionCheck).order_by(SubmissionCheck.checked_at.desc()).limit(limit)).all()
        return [_check_dict(row) for row in rows]


def check(check_id: str) -> dict[str, Any]:
    with SessionLocal() as db:
        row = db.get(SubmissionCheck, check_id)
        if row is None:
            raise NotFound("核验单不存在")
        return _check_dict(row)


def latest_check() -> dict[str, Any] | None:
    rows = checks(1)
    return rows[0] if rows else None


def create_call_draft(payload: dict[str, Any], reqs: list[dict[str, Any]]) -> dict[str, Any]:
    with SessionLocal.begin() as db:
        call_id = f"CALL-{uuid4().hex[:10].upper()}"
        published = as_date(payload.get("published_on"))
        deadline = as_datetime(str(payload.get("deadline_at") or ""), str(payload.get("deadline_tz") or DEFAULT_TZ))
        row = CallVersion(
            id=call_id,
            funder=str(payload.get("funder") or "").strip()[:120] or "未填写资助方",
            title=str(payload.get("title") or "").strip()[:200] or "未命名申报通知",
            version_label=str(payload.get("version_label") or "通知草稿")[:60],
            status="draft",
            published_on=published or date.today(),
            deadline_at=deadline,
            deadline_tz=str(payload.get("deadline_tz") or DEFAULT_TZ),
            source_text=str(payload.get("source_text") or "")[:12000],
            revision=1,
        )
        db.add(row)
        db.flush()
        for index, spec in enumerate(reqs, 1):
            code = str(spec.get("code") or f"R{index:02d}").strip()[:16]
            db.add(
                Requirement(
                    id=f"REQ-{uuid4().hex[:8].upper()}",
                    call_version_id=call_id,
                    code=code,
                    title=str(spec.get("title") or "未命名材料")[:160],
                    section=str(spec.get("section") or "其他材料")[:80],
                    requirement_type=str(spec.get("requirement_type") or "required"),
                    applies_to=str(spec.get("applies_to") or "all"),
                    condition_key=str(spec.get("condition_key") or ""),
                    due_at=as_date(spec.get("due_at")),
                    owner=str(spec.get("owner") or "")[:80],
                    source_quote=str(spec.get("source_quote") or "")[:2000],
                    source_location=str(spec.get("source_location") or "")[:80],
                    status="needs_review",
                )
            )
        result = _call_dict(row)
        result["requirements"] = reqs
        return result


def activate_call(call_id: str) -> dict[str, Any]:
    with SessionLocal.begin() as db:
        target = db.get(CallVersion, call_id)
        if target is None:
            raise NotFound("通知版本不存在")
        for row in db.scalars(select(CallVersion)).all():
            if row.id != call_id and row.status == "active":
                row.status = "superseded"
        target.status = "active"
        return _call_dict(target)


def legacy_records(limit: int = 30) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(
            select(Record).where(Record.kind == "grant-binder").order_by(Record.created_at.desc()).limit(limit)
        ).all()
        return [
            {
                "id": row.id,
                "status": row.status,
                "summary": row.result.get("summary", ""),
                "created_at": _iso(row.created_at),
            }
            for row in rows
        ]


def get_record(record_id: str) -> dict[str, Any] | None:
    with SessionLocal() as db:
        row = db.get(Record, record_id)
        if row is None:
            return None
        return {
            "id": row.id,
            "kind": row.kind,
            "status": row.status,
            "fields": row.fields,
            "result": row.result,
            "created_at": _iso(row.created_at),
        }


def save_legacy(fields: dict[str, Any], result: dict[str, Any], record_id: str) -> None:
    with SessionLocal.begin() as db:
        db.add(
            Record(
                id=record_id,
                kind="grant-binder",
                status=str(result.get("status") or "ok"),
                fields=fields,
                result=result,
            )
        )


def save_draft(payload: dict[str, Any], draft_id: str) -> str:
    with SessionLocal.begin() as db:
        db.add(AssistantDraft(id=draft_id, payload=payload))
    return draft_id


def save_review(payload: dict[str, Any], memo_title: str, memo_body: str, review_id: str = "") -> dict[str, Any]:
    context = payload.get("context") or {}
    application = context.get("application") or {}
    check = context.get("check") or {}
    with SessionLocal.begin() as db:
        if review_id:
            existing = db.get(GrantReview, review_id)
            if existing is not None:
                return _review_dict(existing)
        row = GrantReview(
            id=review_id or f"grant-review-{uuid4().hex[:12]}",
            application_id=str(application.get("id") or ""),
            application_revision=int(application.get("revision") or 0),
            check_id=str(check.get("id") or ""),
            status=str(payload.get("status") or "blocked"),
            severity=str(payload.get("severity") or "high"),
            payload=_jsonable(payload),
            memo_title=memo_title[:200],
            memo_body=memo_body[:20000],
            memo_revision=1,
        )
        db.add(row)
        db.flush()
        return _review_dict(row)


def get_review(review_id: str) -> dict[str, Any]:
    with SessionLocal() as db:
        row = db.get(GrantReview, review_id)
        if row is None:
            raise NotFound("复核单不存在")
        return _review_dict(row)


def update_review(review_id: str, base_revision: int, memo_title: str, memo_body: str) -> dict[str, Any]:
    with SessionLocal.begin() as db:
        row = db.get(GrantReview, review_id)
        if row is None:
            raise NotFound("复核单不存在")
        if row.memo_revision != int(base_revision):
            raise RevisionConflict("这份复核单已在另一个页面更新，请刷新后再保存。", row.memo_revision)
        changed = cast(
            CursorResult[Any],
            db.execute(
                update(GrantReview)
                .where(GrantReview.id == review_id, GrantReview.memo_revision == int(base_revision))
                .values(
                    memo_title=memo_title.strip()[:200] or row.memo_title,
                    memo_body=memo_body.strip()[:20000],
                    memo_revision=int(base_revision) + 1,
                    updated_at=datetime.now(timezone.utc),
                )
            ),
        )
        if changed.rowcount != 1:
            fresh = db.get(GrantReview, review_id)
            latest = fresh.memo_revision if fresh is not None else int(base_revision)
            raise RevisionConflict("这份复核单已在另一个页面更新，请刷新后再保存。", latest)
    return get_review(review_id)


def get_draft(draft_id: str) -> dict[str, Any] | None:
    with SessionLocal() as db:
        row = db.get(AssistantDraft, draft_id)
        return _as_dict(row) if row else None


def counts_for_health() -> dict[str, int]:
    with SessionLocal() as db:
        return {
            "calls": db.scalar(select(func.count()).select_from(CallVersion)) or 0,
            "requirements": db.scalar(select(func.count()).select_from(Requirement)) or 0,
            "attachments": db.scalar(select(func.count()).select_from(Attachment)) or 0,
            "checks": db.scalar(select(func.count()).select_from(SubmissionCheck)) or 0,
            "reviews": db.scalar(select(func.count()).select_from(GrantReview)) or 0,
        }


__all__ = [
    "ATTACHMENT_DIR",
    "Base",
    "CallVersion",
    "Requirement",
    "Attachment",
    "Application",
    "GrantReview",
    "SubmissionCheck",
    "activate_call",
    "application",
    "applications",
    "attachment",
    "attachments",
    "call",
    "calls",
    "check",
    "checks",
    "confirmations",
    "counts_for_health",
    "create_call_draft",
    "create_check",
    "get_draft",
    "get_record",
    "get_review",
    "init_db",
    "latest_check",
    "legacy_records",
    "load_attachment_bytes",
    "requirement",
    "requirements",
    "reset_database",
    "save_attachment",
    "save_confirmation",
    "save_draft",
    "save_legacy",
    "save_review",
    "seed_database",
    "snapshot",
    "update_application",
    "update_requirement_owner",
    "update_review",
    "verify_attachment",
]
