"""Independent HTTP provisioning and portal ports.

Revision ID: 0068
Revises: 0067
"""

import hashlib
import json
import os
from urllib.parse import urlsplit, urlunsplit

import sqlalchemy as sa
from alembic import op

revision = "0068"
down_revision = "0067"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    old = db.execute(sa.text("SELECT value FROM settings WHERE key='provisioning.base_url'")).scalar()
    url = urlsplit(old or "")
    # Preserve the actual legacy listener; the advertised URL may use a proxy port.
    http_port = int(os.environ.get("NODUS_PORT") or url.port or 8000)
    portal_port = 8443 if http_port != 8443 else 9443
    for key, value, description in (
        ("portal.port", portal_port, "Порт портала и диспетчера; применяется перезапуском портала"),
        ("provisioning.http_port", http_port, "Порт HTTP-автонастройки; применяется пересборкой сети"),
    ):
        db.execute(sa.text("INSERT INTO settings(key,value,description) "
                           "VALUES (:k,CAST(:v AS jsonb),:d) ON CONFLICT(key) DO NOTHING"),
                   {"k": key, "v": json.dumps(value), "d": description})
    if url.scheme == "https":
        value = urlunsplit(("http", url.netloc, url.path, "", ""))
        db.execute(sa.text("UPDATE settings SET value=CAST(:v AS jsonb) "
                           "WHERE key='provisioning.base_url'"), {"v": json.dumps(value)})
    # Keep the existing portal access policy for the new provisioning service.
    db.execute(sa.text("UPDATE settings SET value=jsonb_set(value,'{provisioning}', "
                       "COALESCE(value->'portal','{\"mode\":\"nets\",\"nets\":[]}'::jsonb)) "
                       "WHERE key='firewall.services' AND NOT value ? 'provisioning'"))
    db.execute(sa.text("UPDATE settings SET value='true'::jsonb WHERE key='auth.cookie_secure' "
                       "AND EXISTS (SELECT 1 FROM tls_certificate WHERE https_enabled)"))
    # Correct only unchanged built-in templates: P330=1 is HTTP, 2 was TFTP.
    original_templates = {
        "b551e66c10e60493151d5e1ea707d7c750a2d83b7bc7c7e0ce816b031bc54a46",
        "13c0c66e873c3640d388865d5a74eaf17f73dbe31a6a58e89b96ac7578765c35",
        "fe828f65d52c40a319744bf36359f7fc8c5cd59469478280e4b2bbdc73980c42",
    }
    for mid, template in db.execute(sa.text("SELECT id,template_body FROM phone_models")):
        if hashlib.sha256(template.encode()).hexdigest() in original_templates:
            db.execute(sa.text("UPDATE phone_models SET template_body=:b WHERE id=:id"),
                       {"id": mid, "b": template.replace("<P330>2</P330>", "<P330>1</P330>")})


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key IN ('portal.port','provisioning.http_port')")
    op.execute("UPDATE settings SET value=value-'provisioning' WHERE key='firewall.services'")
