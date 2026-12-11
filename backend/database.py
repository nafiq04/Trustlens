"""
SQLite database schema, connection management, audit logging, and idempotent demo seeding.
Implements the 16 logical tables from TRUSTLENS Section 11 plus reference_directory.
"""
import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any, Optional

import config
from backend.auth import hash_password

REQUIRED_TABLES = [
    "users",
    "organisations",
    "organisation_members",
    "organisation_documents",
    "publications",
    "publication_reviews",
    "payment_destinations",
    "qr_registry",
    "qr_key_metadata",
    "scan_logs",
    "general_verification_checks",
    "public_reports",
    "report_evidence",
    "awareness_modules",
    "awareness_results",
    "audit_logs",
    "reference_directory",
]


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Open a SQLite connection with row_factory, WAL mode, and foreign keys enabled."""
    path = db_path or config.DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def log_audit(
    conn: sqlite3.Connection,
    actor_user_id: Optional[int],
    actor_role: Optional[str],
    action: str,
    target_type: str,
    target_id: Any,
    details: Optional[dict] = None,
    ip_address: Optional[str] = None,
) -> None:
    """Insert an immutable audit event into audit_logs."""
    conn.execute(
        """
        INSERT INTO audit_logs (
            actor_user_id, actor_role, action, target_type, target_id,
            details_json, ip_address, timestamp
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            actor_user_id,
            actor_role,
            action,
            target_type,
            str(target_id) if target_id is not None else "",
            json.dumps(details or {}),
            ip_address or "internal",
            utc_now_iso(),
        ),
    )


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('PUBLIC', 'ORGANISATION', 'ADMIN')),
    account_status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (account_status IN ('ACTIVE', 'SUSPENDED')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS organisations (
    organisation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL REFERENCES users(user_id),
    name TEXT NOT NULL,
    org_type TEXT NOT NULL,
    registration_no TEXT NOT NULL,
    contact_email TEXT NOT NULL,
    contact_phone TEXT NOT NULL,
    website_url TEXT DEFAULT '',
    address TEXT DEFAULT '',
    description TEXT DEFAULT '',
    verification_status TEXT NOT NULL DEFAULT 'PENDING_REVIEW'
        CHECK (verification_status IN (
            'PENDING_REVIEW', 'VERIFIED', 'NEEDS_CORRECTION',
            'UNVERIFIED', 'SUSPENDED', 'REVOKED'
        )),
    review_notes TEXT DEFAULT '',
    reviewed_by INTEGER REFERENCES users(user_id),
    reviewed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS organisation_members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(organisation_id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    member_role TEXT NOT NULL DEFAULT 'OWNER',
    created_at TEXT NOT NULL,
    UNIQUE (organisation_id, user_id)
);

CREATE TABLE IF NOT EXISTS organisation_documents (
    document_id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(organisation_id) ON DELETE CASCADE,
    doc_type TEXT NOT NULL,
    file_name TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (review_status IN ('PENDING', 'REVIEWED', 'FLAGGED')),
    uploaded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS publications (
    publication_id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(organisation_id) ON DELETE CASCADE,
    created_by_user_id INTEGER NOT NULL REFERENCES users(user_id),
    type TEXT NOT NULL CHECK (type IN ('EVENT', 'ANNOUNCEMENT', 'DONATION_CAMPAIGN')),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    venue TEXT DEFAULT '',
    submitted_url TEXT NOT NULL,
    approved_url TEXT DEFAULT '',
    contact_info TEXT DEFAULT '',
    beneficiary_info TEXT DEFAULT '',
    fundraising_target REAL,
    status TEXT NOT NULL DEFAULT 'PENDING_REVIEW'
        CHECK (status IN (
            'DRAFT', 'PENDING_REVIEW', 'NEEDS_CORRECTION',
            'APPROVED', 'REJECTED', 'ACTIVE', 'SUSPENDED', 'REVOKED', 'EXPIRED'
        )),
    start_at TEXT DEFAULT '',
    end_at TEXT DEFAULT '',
    submitted_at TEXT,
    approved_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS publication_reviews (
    review_id INTEGER PRIMARY KEY AUTOINCREMENT,
    publication_id INTEGER NOT NULL REFERENCES publications(publication_id) ON DELETE CASCADE,
    reviewer_id INTEGER NOT NULL REFERENCES users(user_id),
    decision TEXT NOT NULL CHECK (decision IN ('APPROVED', 'REJECTED', 'NEEDS_CORRECTION', 'PENDING', 'SUSPENDED', 'REVOKED')),
    reason TEXT NOT NULL,
    reviewed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payment_destinations (
    destination_id INTEGER PRIMARY KEY AUTOINCREMENT,
    publication_id INTEGER NOT NULL REFERENCES publications(publication_id) ON DELETE CASCADE,
    account_holder_name TEXT NOT NULL,
    provider TEXT NOT NULL,
    account_reference_masked TEXT NOT NULL,
    account_reference_protected TEXT NOT NULL,
    evidence_notes TEXT DEFAULT '',
    matching_status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (matching_status IN ('PENDING', 'MATCHED', 'MISMATCHED', 'NEEDS_REVIEW')),
    verified_by INTEGER REFERENCES users(user_id),
    verified_at TEXT
);

CREATE TABLE IF NOT EXISTS qr_registry (
    qr_id INTEGER PRIMARY KEY AUTOINCREMENT,
    publication_id INTEGER NOT NULL REFERENCES publications(publication_id) ON DELETE CASCADE,
    reference_id TEXT NOT NULL UNIQUE,
    qr_format_version TEXT NOT NULL DEFAULT 'V2-H-XOR-SHA256',
    target_angle_deg REAL NOT NULL DEFAULT 45.0,
    tolerance_deg REAL NOT NULL DEFAULT 5.0,
    image_path TEXT DEFAULT '',
    poster_path TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'PENDING_ISSUANCE'
        CHECK (status IN ('PENDING_ISSUANCE', 'ACTIVE', 'SUSPENDED', 'REVOKED', 'EXPIRED', 'REPLACED')),
    issued_by INTEGER REFERENCES users(user_id),
    issued_at TEXT,
    expires_at TEXT,
    revoked_at TEXT,
    revoked_reason TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS qr_key_metadata (
    key_id INTEGER PRIMARY KEY AUTOINCREMENT,
    qr_id INTEGER NOT NULL REFERENCES qr_registry(qr_id) ON DELETE CASCADE,
    reference_id TEXT NOT NULL UNIQUE,
    key_version TEXT NOT NULL DEFAULT 'SHA256-359MOD-v1',
    mask_type TEXT NOT NULL DEFAULT 'SHA256_DATA_MASK',
    secret_material_protected TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scan_logs (
    scan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    qr_id INTEGER REFERENCES qr_registry(qr_id) ON DELETE SET NULL,
    reference_id_detected TEXT DEFAULT '',
    scanner_user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    result_state TEXT NOT NULL,
    measured_angle_deg REAL,
    angle_passed INTEGER NOT NULL DEFAULT 0,
    key_passed INTEGER NOT NULL DEFAULT 0,
    lifecycle_passed INTEGER NOT NULL DEFAULT 0,
    latency_ms REAL DEFAULT 0.0,
    source_mode TEXT DEFAULT 'upload',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS general_verification_checks (
    check_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    submitted_type TEXT NOT NULL,
    submitted_value TEXT NOT NULL,
    decoded_destination TEXT DEFAULT '',
    result_status TEXT NOT NULL,
    matched_fields_json TEXT DEFAULT '[]',
    unverified_fields_json TEXT DEFAULT '[]',
    risk_indicators_json TEXT DEFAULT '[]',
    source_summary TEXT DEFAULT '',
    checked_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS public_reports (
    report_id INTEGER PRIMARY KEY AUTOINCREMENT,
    reporter_user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    target_type TEXT NOT NULL,
    target_reference TEXT NOT NULL,
    publication_id INTEGER REFERENCES publications(publication_id) ON DELETE SET NULL,
    category TEXT NOT NULL,
    explanation TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'SUBMITTED'
        CHECK (status IN ('SUBMITTED', 'UNDER_REVIEW', 'NEEDS_INFORMATION', 'ACTION_TAKEN', 'DISMISSED', 'CLOSED')),
    moderator_id INTEGER REFERENCES users(user_id),
    moderator_notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS report_evidence (
    evidence_id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id INTEGER NOT NULL REFERENCES public_reports(report_id) ON DELETE CASCADE,
    file_name TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    description TEXT DEFAULT '',
    uploaded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS awareness_modules (
    module_id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    module_type TEXT NOT NULL,
    description TEXT NOT NULL,
    content_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    display_order INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS awareness_results (
    result_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    session_token TEXT DEFAULT '',
    module_id INTEGER NOT NULL REFERENCES awareness_modules(module_id) ON DELETE CASCADE,
    pre_score INTEGER,
    post_score INTEGER,
    max_score INTEGER NOT NULL,
    answers_json TEXT DEFAULT '{}',
    completed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    actor_role TEXT DEFAULT '',
    action TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT DEFAULT '',
    details_json TEXT DEFAULT '{}',
    ip_address TEXT DEFAULT 'internal',
    timestamp TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reference_directory (
    ref_id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    entity_name TEXT NOT NULL,
    identifier TEXT NOT NULL,
    source_label TEXT NOT NULL,
    record_status TEXT NOT NULL,
    details_json TEXT DEFAULT '{}',
    is_simulated INTEGER NOT NULL DEFAULT 1
);
"""


def init_db(db_path: Optional[str] = None) -> None:
    """Create all database tables if they do not exist."""
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()

def seed_initial_data(db_path: Optional[str] = None) -> None:
    """Populate idempotent demo accounts, Malaysian organisations, and reference records."""
    conn = get_connection(db_path)
    try:
        now = utc_now_iso()

        demo_users = [
            ("admin@trustlens.my", "Dr. Aiman Hakim (System Verifier)", "Admin@123", "ADMIN"),
            ("cyberclub@usim.edu.my", "Kelab Keselamatan Siber USIM", "Org@123", "ORGANISATION"),
            ("amanah@peduliummah.org.my", "Yayasan Peduli Ummah Malaysia", "Org@123", "ORGANISATION"),
            ("events@beliaharapan.my", "Kelab Belia Harapan Nilai", "Org@123", "ORGANISATION"),
            ("public@trustlens.my", "Nurul Huda (Public User)", "Public@123", "PUBLIC"),
        ]

        user_ids: dict[str, int] = {}
        for email, full_name, password, role in demo_users:
            existing = conn.execute(
                "SELECT user_id FROM users WHERE email = ?", (email,)
            ).fetchone()
            if existing is None:
                cur = conn.execute(
                    """
                    INSERT INTO users (email, full_name, password_hash, role, account_status, created_at)
                    VALUES (?, ?, ?, ?, 'ACTIVE', ?)
                    """,
                    (email, full_name, hash_password(password), role, now),
                )
                user_ids[email] = cur.lastrowid
            else:
                user_ids[email] = existing["user_id"]

        admin_id = user_ids["admin@trustlens.my"]

        demo_orgs = [
            {
                "owner_email": "cyberclub@usim.edu.my",
                "name": "Kelab Keselamatan Siber USIM",
                "org_type": "University Student Society",
                "registration_no": "USIM-HEP-CS-2026-014",
                "contact_email": "cyberclub@usim.edu.my",
                "contact_phone": "+606-798-8000",
                "website_url": "https://fst.usim.edu.my",
                "address": "Fakulti Sains dan Teknologi, USIM, 71800 Nilai, Negeri Sembilan",
                "description": "Student cybersecurity society hosting awareness talks, CTF workshops, and campus tech seminars.",
                "verification_status": "VERIFIED",
                "review_notes": "Official university club endorsement letter verified by System Admin.",
                "reviewed_by": admin_id,
                "reviewed_at": now,
                "doc_type": "University Approval Letter",
                "doc_name": "usim_hep_endorsement_2026.pdf",
                "doc_status": "REVIEWED",
            },
            {
                "owner_email": "amanah@peduliummah.org.my",
                "name": "Yayasan Peduli Ummah Malaysia",
                "org_type": "Registered Humanitarian NGO",
                "registration_no": "PPM-019-10-24052021",
                "contact_email": "amanah@peduliummah.org.my",
                "contact_phone": "+603-8920-4412",
                "website_url": "https://peduliummah.org.my",
                "address": "Bandar Baru Bangi, 43650 Selangor",
                "description": "Community welfare and disaster relief NGO coordinating transparent flood aid and student meal funds.",
                "verification_status": "VERIFIED",
                "review_notes": "ROS PPM certificate and official bank header letter matched.",
                "reviewed_by": admin_id,
                "reviewed_at": now,
                "doc_type": "ROS Registration Certificate",
                "doc_name": "ros_ppm_peduli_ummah.pdf",
                "doc_status": "REVIEWED",
            },
            {
                "owner_email": "events@beliaharapan.my",
                "name": "Kelab Belia Harapan Nilai",
                "org_type": "Community Youth Club",
                "registration_no": "ROY-NS-2025-088",
                "contact_email": "events@beliaharapan.my",
                "contact_phone": "+6019-224-5510",
                "website_url": "https://beliaharapan.my",
                "address": "Taman Semarak, 71800 Nilai, Negeri Sembilan",
                "description": "Local youth association running community sports, volunteerism, and digital literacy clinics.",
                "verification_status": "PENDING_REVIEW",
                "review_notes": "",
                "reviewed_by": None,
                "reviewed_at": None,
                "doc_type": "Youth Club Constitution & Registration",
                "doc_name": "roy_belia_harapan_2025.pdf",
                "doc_status": "PENDING",
            },
        ]

        for org in demo_orgs:
            owner_id = user_ids[org["owner_email"]]
            existing_org = conn.execute(
                "SELECT organisation_id FROM organisations WHERE registration_no = ?",
                (org["registration_no"],),
            ).fetchone()
            if existing_org is None:
                cur = conn.execute(
                    """
                    INSERT INTO organisations (
                        owner_user_id, name, org_type, registration_no,
                        contact_email, contact_phone, website_url, address, description,
                        verification_status, review_notes, reviewed_by, reviewed_at, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        owner_id,
                        org["name"],
                        org["org_type"],
                        org["registration_no"],
                        org["contact_email"],
                        org["contact_phone"],
                        org["website_url"],
                        org["address"],
                        org["description"],
                        org["verification_status"],
                        org["review_notes"],
                        org["reviewed_by"],
                        org["reviewed_at"],
                        now,
                    ),
                )
                org_id = cur.lastrowid
                conn.execute(
                    """
                    INSERT OR IGNORE INTO organisation_members (organisation_id, user_id, member_role, created_at)
                    VALUES (?, ?, 'OWNER', ?)
                    """,
                    (org_id, owner_id, now),
                )
                doc_placeholder_path = os.path.join(config.DOCS_DIR, org["doc_name"])
                os.makedirs(config.DOCS_DIR, exist_ok=True)
                if not os.path.exists(doc_placeholder_path):
                    with open(doc_placeholder_path, "w", encoding="utf-8") as df:
                        df.write(f"Demo verification document placeholder for {org['name']} ({org['registration_no']}).\n")
                conn.execute(
                    """
                    INSERT INTO organisation_documents (
                        organisation_id, doc_type, file_name, storage_path, review_status, uploaded_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        org_id,
                        org["doc_type"],
                        org["doc_name"],
                        doc_placeholder_path,
                        org["doc_status"],
                        now,
                    ),
                )
                log_audit(
                    conn,
                    admin_id if org["reviewed_by"] else owner_id,
                    "ADMIN" if org["reviewed_by"] else "ORGANISATION",
                    "SEED_ORG_CREATED",
                    "organisation",
                    org_id,
                    {"name": org["name"], "status": org["verification_status"]},
                )

        # Seed clearly labelled simulated external reference records (for Route B demo checks)
        if conn.execute("SELECT COUNT(*) FROM reference_directory").fetchone()[0] == 0:
            refs = [
                (
                    "ORGANISATION",
                    "Yayasan Peduli Ummah Malaysia",
                    "PPM-019-10-24052021",
                    "Simulated ROS/JPPM Reference Directory (Prototype Demo)",
                    "VERIFIED_RECORD",
                    {"registered_state": "Selangor", "category": "Kebajikan & Bencana", "active": True},
                ),
                (
                    "ORGANISATION",
                    "Kelab Keselamatan Siber USIM",
                    "USIM-HEP-CS-2026-014",
                    "Simulated University Registry (Prototype Demo)",
                    "VERIFIED_RECORD",
                    {"institution": "Universiti Sains Islam Malaysia", "faculty": "FST"},
                ),
                (
                    "BANK_ACCOUNT",
                    "Maybank — Yayasan Peduli Ummah Malaysia",
                    "562263541889",
                    "Simulated Verified Charity Account Registry",
                    "VERIFIED_RECORD",
                    {"bank": "Maybank Islamic", "owner": "Yayasan Peduli Ummah Malaysia"},
                ),
                (
                    "BANK_ACCOUNT",
                    "Suspicious Mule Demo Account",
                    "164019882341",
                    "Simulated Suspicious-Account Alert List (Prototype Demo)",
                    "SUSPICIOUS_INDICATORS",
                    {"reports_flagged": 7, "note": "Simulated test mule account for demo verification."},
                ),
                (
                    "PHONE",
                    "Suspicious Scam Hotline Demo",
                    "+6011-9988-7766",
                    "Simulated Community Scam Alert List (Prototype Demo)",
                    "SUSPICIOUS_INDICATORS",
                    {"reports_flagged": 5, "note": "Simulated fake charity WhatsApp contact for testing."},
                ),
            ]
            for cat, name, ident, src, status, details in refs:
                conn.execute(
                    """
                    INSERT INTO reference_directory (
                        category, entity_name, identifier, source_label, record_status, details_json, is_simulated
                    ) VALUES (?, ?, ?, ?, ?, ?, 1)
                    """,
                    (cat, name, ident, src, status, json.dumps(details)),
                )

        conn.commit()
    finally:
        conn.close()


def seed_phase2_publications(db_path: Optional[str] = None) -> None:
    """Seed idempotent Phase 2 publications, Secure QR registrations, and payment destinations."""
    from backend.qr_engine.crypto_mask import generate_secure_qr_bundle

    conn = get_connection(db_path)
    try:
        if conn.execute("SELECT COUNT(*) FROM publications").fetchone()[0] > 0:
            return

        now = utc_now_iso()
        admin = conn.execute("SELECT user_id FROM users WHERE email = 'admin@trustlens.my'").fetchone()
        usim_org = conn.execute(
            "SELECT organisation_id, owner_user_id, name FROM organisations WHERE registration_no = 'USIM-HEP-CS-2026-014'"
        ).fetchone()
        ngo_org = conn.execute(
            "SELECT organisation_id, owner_user_id, name FROM organisations WHERE registration_no = 'PPM-019-10-24052021'"
        ).fetchone()
        if not (admin and usim_org and ngo_org):
            return

        admin_id = admin["user_id"]
        legacy_keys = {}
        if os.path.exists(config.LEGACY_KEYS_PATH):
            with open(config.LEGACY_KEYS_PATH, "r", encoding="utf-8") as fh:
                legacy_keys = json.load(fh)

        # Pub 1: Active Event bound to printed physical FYP sheet SN-000001
        if "SN-000001" in legacy_keys:
            cur1 = conn.execute(
                """
                INSERT INTO publications (
                    organisation_id, created_by_user_id, type, title, description, venue,
                    submitted_url, approved_url, contact_info, status, start_at, end_at,
                    submitted_at, approved_at, created_at
                ) VALUES (?, ?, 'EVENT', ?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?, ?, ?, ?)
                """,
                (
                    usim_org["organisation_id"],
                    usim_org["owner_user_id"],
                    "USIM National Cybersecurity & Quishing Defense Symposium 2026",
                    "Official campus seminar and live Secure QR authentication showcase by Kelab Keselamatan Siber USIM.",
                    "Dewan Kuliah Pusat 3, USIM Nilai",
                    "https://fst.usim.edu.my/cyber-symposium-2026",
                    "https://fst.usim.edu.my/cyber-symposium-2026",
                    "cyberclub@usim.edu.my",
                    "2026-12-18T09:00:00Z",
                    "2026-12-18T17:00:00Z",
                    now,
                    now,
                    now,
                ),
            )
            pub1_id = cur1.lastrowid
            b1 = generate_secure_qr_bundle(
                reference_id="SN-000001",
                title="USIM National Cybersecurity & Quishing Defense Symposium 2026",
                org_name=usim_org["name"],
                pub_type="EVENT",
                out_dir=config.QRS_DIR,
                legacy_seed=int(legacy_keys["SN-000001"]),
            )
            q1_id = conn.execute(
                """
                INSERT INTO qr_registry (
                    publication_id, reference_id, qr_format_version, target_angle_deg, tolerance_deg,
                    image_path, poster_path, status, issued_by, issued_at
                ) VALUES (?, 'SN-000001', 'V2-H-XOR-LEGACY', ?, ?, ?, ?, 'ACTIVE', ?, ?)
                """,
                (pub1_id, config.THETA_DEG, config.TOLERANCE_DEG, b1["qr_path"], b1["poster_path"], admin_id, now),
            ).lastrowid
            conn.execute(
                """
                INSERT INTO qr_key_metadata (
                    qr_id, reference_id, key_version, mask_type, secret_material_protected, created_at
                ) VALUES (?, 'SN-000001', 'LEGACY-FYP-v1', 'LEGACY_FYP_PRNG', ?, ?)
                """,
                (q1_id, b1["secret_material"], now),
            )
            conn.execute(
                """
                INSERT INTO publication_reviews (publication_id, reviewer_id, decision, reason, reviewed_at)
                VALUES (?, ?, 'APPROVED', 'Verified official USIM seminar and registration link.', ?)
                """,
                (pub1_id, admin_id, now),
            )

        # Pub 2: Revoked Campaign bound to printed physical FYP sheet SN-000002 (Demo 3)
        if "SN-000002" in legacy_keys:
            cur2 = conn.execute(
                """
                INSERT INTO publications (
                    organisation_id, created_by_user_id, type, title, description,
                    submitted_url, approved_url, contact_info, beneficiary_info, fundraising_target,
                    status, start_at, end_at, submitted_at, approved_at, created_at
                ) VALUES (?, ?, 'DONATION_CAMPAIGN', ?, ?, ?, ?, ?, ?, ?, 'REVOKED', ?, ?, ?, ?, ?)
                """,
                (
                    ngo_org["organisation_id"],
                    ngo_org["owner_user_id"],
                    "Tabung Kilat Bantuan Banjir Pantai Timur (Batch 1)",
                    "Emergency flood relief campaign (Batch 1 — closed and superseded; old posters revoked).",
                    "https://peduliummah.org.my/donate/banjir-batch1",
                    "https://peduliummah.org.my/donate/banjir-batch1",
                    "amanah@peduliummah.org.my",
                    "Mangsa Banjir Kelantan & Terengganu",
                    50000.0,
                    "2026-11-01T00:00:00Z",
                    "2026-11-30T23:59:59Z",
                    now,
                    now,
                    now,
                ),
            )
            pub2_id = cur2.lastrowid
            b2 = generate_secure_qr_bundle(
                reference_id="SN-000002",
                title="Tabung Kilat Bantuan Banjir Pantai Timur (Batch 1)",
                org_name=ngo_org["name"],
                pub_type="DONATION_CAMPAIGN",
                out_dir=config.QRS_DIR,
                legacy_seed=int(legacy_keys["SN-000002"]),
            )
            revoke_reason = "Campaign closed and poster revoked by Admin after duplicate poster report"
            q2_id = conn.execute(
                """
                INSERT INTO qr_registry (
                    publication_id, reference_id, qr_format_version, target_angle_deg, tolerance_deg,
                    image_path, poster_path, status, issued_by, issued_at, revoked_at, revoked_reason
                ) VALUES (?, 'SN-000002', 'V2-H-XOR-LEGACY', ?, ?, ?, ?, 'REVOKED', ?, ?, ?, ?)
                """,
                (
                    pub2_id, config.THETA_DEG, config.TOLERANCE_DEG, b2["qr_path"], b2["poster_path"],
                    admin_id, now, now, revoke_reason,
                ),
            ).lastrowid
            conn.execute(
                """
                INSERT INTO qr_key_metadata (
                    qr_id, reference_id, key_version, mask_type, secret_material_protected, created_at
                ) VALUES (?, 'SN-000002', 'LEGACY-FYP-v1', 'LEGACY_FYP_PRNG', ?, ?)
                """,
                (q2_id, b2["secret_material"], now),
            )
            conn.execute(
                """
                INSERT INTO publication_reviews (publication_id, reviewer_id, decision, reason, reviewed_at)
                VALUES (?, ?, 'REVOKED', ?, ?)
                """,
                (pub2_id, admin_id, revoke_reason, now),
            )

        # Pub 3: Active SHA-256 Donation Campaign TL000101 (Demo 2)
        cur3 = conn.execute(
            """
            INSERT INTO publications (
                organisation_id, created_by_user_id, type, title, description,
                submitted_url, approved_url, contact_info, beneficiary_info, fundraising_target,
                status, start_at, end_at, submitted_at, approved_at, created_at
            ) VALUES (?, ?, 'DONATION_CAMPAIGN', ?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?, ?, ?, ?)
            """,
            (
                ngo_org["organisation_id"],
                ngo_org["owner_user_id"],
                "Tabung Bantuan Makanan Pelajar Asnaf & Bencana 2026",
                "Verified food aid and student welfare fund managed by Yayasan Peduli Ummah Malaysia.",
                "https://peduliummah.org.my/donate/pelajar-2026",
                "https://peduliummah.org.my/donate/pelajar-2026",
                "amanah@peduliummah.org.my",
                "Pelajar Asnaf & Keluarga Terjejas Bencana",
                35000.0,
                "2026-12-01T00:00:00Z",
                "2027-02-28T23:59:59Z",
                now,
                now,
                now,
            ),
        )
        pub3_id = cur3.lastrowid
        conn.execute(
            """
            INSERT INTO payment_destinations (
                publication_id, account_holder_name, provider,
                account_reference_masked, account_reference_protected,
                evidence_notes, matching_status, verified_by, verified_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'MATCHED', ?, ?)
            """,
            (
                pub3_id,
                "Yayasan Peduli Ummah Malaysia",
                "Maybank Islamic",
                "5622-****-1889",
                "562263541889",
                "Official Maybank Islamic corporate statement header verified.",
                admin_id,
                now,
            ),
        )
        b3 = generate_secure_qr_bundle(
            reference_id="TL000101",
            title="Tabung Bantuan Makanan Pelajar Asnaf & Bencana 2026",
            org_name=ngo_org["name"],
            pub_type="DONATION_CAMPAIGN",
            out_dir=config.QRS_DIR,
            target_angle_deg=config.THETA_DEG,
            tolerance_deg=config.TOLERANCE_DEG,
        )
        q3_id = conn.execute(
            """
            INSERT INTO qr_registry (
                publication_id, reference_id, qr_format_version, target_angle_deg, tolerance_deg,
                image_path, poster_path, status, issued_by, issued_at
            ) VALUES (?, 'TL000101', 'V2-H-XOR-SHA256', ?, ?, ?, ?, 'ACTIVE', ?, ?)
            """,
            (pub3_id, config.THETA_DEG, config.TOLERANCE_DEG, b3["qr_path"], b3["poster_path"], admin_id, now),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO qr_key_metadata (
                qr_id, reference_id, key_version, mask_type, secret_material_protected, created_at
            ) VALUES (?, 'TL000101', 'SHA256-359MOD-v1', 'SHA256_DATA_MASK', ?, ?)
            """,
            (q3_id, b3["secret_material"], now),
        )
        conn.execute(
            """
            INSERT INTO publication_reviews (publication_id, reviewer_id, decision, reason, reviewed_at)
            VALUES (?, ?, 'APPROVED', 'Campaign evidence and Maybank Islamic account holder matched.', ?)
            """,
            (pub3_id, admin_id, now),
        )

        # Pub 4: Pending Review Event waiting in Admin Queue
        conn.execute(
            """
            INSERT INTO publications (
                organisation_id, created_by_user_id, type, title, description, venue,
                submitted_url, contact_info, status, start_at, end_at, submitted_at, created_at
            ) VALUES (?, ?, 'EVENT', ?, ?, ?, ?, ?, 'PENDING_REVIEW', ?, ?, ?, ?)
            """,
            (
                usim_org["organisation_id"],
                usim_org["owner_user_id"],
                "Bengkel Kesedaran Penipuan QR & Kewangan Digital Nilai",
                "Community hands-on workshop teaching students and local residents how to spot quishing posters.",
                "Kompleks Islam Tuanku Muhriz, USIM",
                "https://fst.usim.edu.my/bengkel-quishing-nilai",
                "cyberclub@usim.edu.my",
                "2026-12-22T14:00:00Z",
                "2026-12-22T17:00:00Z",
                now,
                now,
            ),
        )

        log_audit(
            conn,
            admin_id,
            "ADMIN",
            "PHASE2_DEMO_SEEDED",
            "system",
            "publications",
            {"seeded_qrs": ["SN-000001", "SN-000002", "TL000101"], "pending_pub": 1},
        )
        conn.commit()
    finally:
        conn.close()


def seed_phase5_community(db_path: Optional[str] = None) -> None:
    """Seed idempotent Phase 5 awareness modules and initial sample public report."""
    conn = get_connection(db_path)
    try:
        now = utc_now_iso()
        if conn.execute("SELECT COUNT(*) FROM awareness_modules").fetchone()[0] == 0:
            m1_content = {
                "simulations": [
                    {
                        "title": "Simulation 1: Quishing Poster with Lookalike Banking Link",
                        "scenario": "A WhatsApp flyer displays a QR code claiming 'Bantuan Tunai Pelajar RM300 — Scan Now'. Decoded URL: http://maybank2u-bantuan-claim.xyz/login",
                        "red_flags": [
                            "Uses insecure http:// and high-abuse .xyz TLD instead of official .com.my / .edu.my domain.",
                            "Uses urgency ('Scan Now' / cash bait) and requests bank login credentials.",
                            "Readable by any ordinary camera app — genuine TRUSTLENS Secure QRs cannot be read by ordinary readers."
                        ],
                    },
                    {
                        "title": "Simulation 2: Substituted Bank Account on a Charity Poster",
                        "scenario": "A copied flood-aid poster keeps the real NGO name 'Yayasan Peduli Ummah Malaysia', but replaces the Maybank account (5622-****-1889) with a personal account (164019882341).",
                        "red_flags": [
                            "Always run Donation Integrity Check or scan the TRUSTLENS Secure QR at 45° ± 5°.",
                            "Verify that the account holder name matches the registered NGO, not an unrelated personal mule account."
                        ],
                    },
                ],
                "checklist": [
                    "Inspect decoded URLs BEFORE tapping Open Link.",
                    "Confirm TRUSTLENS Secure QR passes all 3 checks (Key + 45° Angle + Active Registry).",
                    "Treat 'NO_MATCH_FOUND' as unverified — never as proof of safety.",
                    "Check unfamiliar bank/phone numbers on PDRM Semak Mule before transferring funds.",
                ],
                "questions": [
                    {
                        "prompt": "You scan a QR on a campus noticeboard and it opens http://maybank2u-bantuan-claim.xyz/login. What is the strongest red flag?",
                        "options": [
                            "It uses HTTPS encryption",
                            "It uses HTTP, a suspicious .xyz domain, and an unofficial Maybank lookalike host",
                            "It asks for your student name only",
                            "The QR code is printed in black and white"
                        ],
                        "correct_index": 1,
                        "explanation": "Lookalike banking keywords paired with insecure http:// and .xyz domains are classic quishing indicators.",
                    },
                    {
                        "prompt": "If a standard phone camera app decodes a QR poster immediately into plaintext without angle locking, what does that mean for TRUSTLENS?",
                        "options": [
                            "It is guaranteed to be a verified TRUSTLENS Secure QR",
                            "It is an ordinary/unprotected QR (genuine TRUSTLENS Secure QRs use a 359-module XOR mask unreadable to standard apps)",
                            "It means the campaign has been approved by PDRM",
                            "It proves the bank account belongs to an NGO"
                        ],
                        "correct_index": 1,
                        "explanation": "Genuine TRUSTLENS Secure QRs mask all 359 data modules so ordinary decoders read 0%.",
                    },
                    {
                        "prompt": "A General Verify check on an unknown bank account returns NO_MATCH_FOUND. What should you conclude?",
                        "options": [
                            "The account is 100% safe and verified",
                            "The account is owned by a government agency",
                            "No alert matched in checked sources, so it remains unverified — verify via PDRM Semak Mule before paying",
                            "You should immediately transfer a small test amount"
                        ],
                        "correct_index": 2,
                        "explanation": "Absence of a scam report does not prove safety. TRUSTLENS separates unverified items from verified records.",
                    },
                    {
                        "prompt": "Even if a Secure QR passes key and 45° angle checks, why does TRUSTLENS still perform a backend registry check?",
                        "options": [
                            "To check whether the publication or QR has since been REVOKED, SUSPENDED, or EXPIRED",
                            "To make the camera focus faster",
                            "To compress the QR PNG image",
                            "To bypass the angle condition"
                        ],
                        "correct_index": 0,
                        "explanation": "Demo 3 shows why cryptographic authentication and backend lifecycle status are separate: old printed posters can be revoked anytime.",
                    },
                ],
            }

            m2_content = {
                "simulations": [
                    {
                        "title": "Simulation 3: Revoked Old Campaign Poster Still Circulating",
                        "scenario": "A closed Batch 1 flood campaign poster (SN-000002) is still pasted on a shop wall after Batch 1 was closed and revoked by System Admin.",
                        "red_flags": [
                            "Even at the exact 45° angle, TRUSTLENS denies access with QR_REVOKED.",
                            "Never rely on a printed image alone; always check live backend status."
                        ],
                    }
                ],
                "checklist": [
                    "Check organisation registration via JPPM/ROS eROSES or SSM e-Info.",
                    "Confirm the donation account holder name matches the NGO's official name.",
                    "Report suspicious posters or tampered payment details to TRUSTLENS moderators.",
                ],
                "questions": [
                    {
                        "prompt": "A donor scans a printed charity QR at 45° and TRUSTLENS reports QR_REVOKED. What happened?",
                        "options": [
                            "The camera lens is dirty",
                            "The QR key matched, but the Admin revoked that campaign in the backend registry",
                            "The donor held the phone at 46°",
                            "The campaign was automatically approved"
                        ],
                        "correct_index": 1,
                        "explanation": "QR_REVOKED means the backend registry blocked an invalidated or closed campaign poster.",
                    },
                    {
                        "prompt": "When verifying a donation poster, which mismatch indicates payment-destination substitution?",
                        "options": [
                            "The poster uses green branding",
                            "The account number on the poster differs from the admin-approved TRUSTLENS campaign record",
                            "The campaign has a fundraising target",
                            "The NGO provides a contact email"
                        ],
                        "correct_index": 1,
                        "explanation": "Attackers often paste a different bank account number over legitimate charity flyers.",
                    },
                    {
                        "prompt": "Does TRUSTLENS hold or guarantee donated funds once a campaign is marked VERIFIED_RECORD?",
                        "options": [
                            "Yes, TRUSTLENS acts as a bank escrow",
                            "No — TRUSTLENS verifies identity/payment record matching only and does not process or guarantee fund usage",
                            "Yes, for donations below RM500",
                            "Only on weekends"
                        ],
                        "correct_index": 1,
                        "explanation": "TRUSTLENS clearly states its non-custodial boundary: it verifies record matching, not fund transfers.",
                    },
                ],
            }

            conn.execute(
                """
                INSERT INTO awareness_modules (slug, title, module_type, description, content_json, status, display_order)
                VALUES (?, ?, 'SIMULATION_AND_QUIZ', ?, ?, 'ACTIVE', 1)
                """,
                (
                    "quishing-defense-101",
                    "Quishing & Secure QR Defense Lab",
                    "Interactive simulations and Pre-/Post-Assessment covering quishing URLs, Secure QR checks, and Semak Mule interpretation.",
                    json.dumps(m1_content),
                ),
            )
            conn.execute(
                """
                INSERT INTO awareness_modules (slug, title, module_type, description, content_json, status, display_order)
                VALUES (?, ?, 'SIMULATION_AND_QUIZ', ?, ?, 'ACTIVE', 2)
                """,
                (
                    "donation-safety-checklist",
                    "Safe Digital Donation & Mule-Account Lab",
                    "Spot substituted donation bank accounts, revoked campaign posters, and unverified charity appeals.",
                    json.dumps(m2_content),
                ),
            )

        if conn.execute("SELECT COUNT(*) FROM public_reports").fetchone()[0] == 0:
            pub_user = conn.execute("SELECT user_id FROM users WHERE email = 'public@trustlens.my'").fetchone()
            conn.execute(
                """
                INSERT INTO public_reports (
                    reporter_user_id, target_type, target_reference, publication_id,
                    category, explanation, status, created_at, updated_at
                ) VALUES (?, 'URL', 'http://maybank2u-bantuan-claim.xyz/login', NULL, 'QUISHING', ?, 'SUBMITTED', ?, ?)
                """,
                (
                    pub_user["user_id"] if pub_user else None,
                    "Received via WhatsApp group claiming RM300 student aid; QR opens insecure lookalike .xyz login page.",
                    now,
                    now,
                ),
            )

        conn.commit()
    finally:
        conn.close()
