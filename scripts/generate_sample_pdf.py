"""Generate a valid, pypdf-extractable enterprise PDF knowledge document using pure Python."""

from __future__ import annotations

from pathlib import Path

LINES_PAGE_1 = [
    "CloudNova Security Incident & Escalation Handbook (PDF)",
    "Document ID: SEC-HBK-2026-05 | Classification: Customer Support Reference",
    "",
    "1. Compromised Accounts and Suspected Unauthorized Access",
    "If a customer reports suspicious sign-ins, unexpected API key usage, or phishing:",
    "- Immediately escalate the ticket to the Security Incident Response (IR) team.",
    "- Instruct the customer not to delete logs or browser evidence.",
    "- Do not confirm or deny a broader breach without Security Lead approval.",
    "- Advise rotating all API keys and revoking active sessions from Security Console.",
    "",
    "2. Leaked API Keys and Webhook Secrets",
    "API keys committed to public repositories or shared in screenshots must be",
    "revoked immediately under Settings > Developer > API Keys. CloudNova supports",
    "zero-downtime dual-key rotation: generate a replacement key, update clients,",
    "verify traffic moves to the new key, then revoke the exposed credential.",
]

LINES_PAGE_2 = [
    "3. GDPR Deletion Requests and Legal Inquiries",
    "All formal GDPR Right-to-Erasure requests, subpoenas, regulatory notices, and",
    "threats of legal action MUST be escalated to Privacy/Compliance and Legal",
    "Counsel immediately. Tier 1 agents and AI assistants must never promise",
    "specific deletion deadlines or legal interpretations independently.",
    "",
    "4. Enterprise Support Escalation Matrix",
    "- Severity 1 (Production Outage / Security Incident): 15-minute IR acknowledgment.",
    "- Severity 2 (SSO Outage / Major Regression): 1-hour Lead Engineer response.",
    "- Severity 3 (API 429 / Webhook Delays / Billing Audit): 4-hour response target.",
    "- Severity 4 (General Questions / Feature Inquiries): Next business day.",
]


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_content_stream(lines: list[str]) -> bytes:
    cmds = ["BT", "/F1 11 Tf", "50 750 Td", "15 TL"]
    for line in lines:
        cmds.append(f"({_pdf_escape(line)}) Tj")
        cmds.append("T*")
    cmds.append("ET")
    return "\n".join(cmds).encode("latin-1", errors="replace")


def generate_pdf(output_path: Path) -> None:
    stream1 = _build_content_stream(LINES_PAGE_1)
    stream2 = _build_content_stream(LINES_PAGE_2)

    objects: list[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R /Resources << /Font << /F1 7 0 R >> >> >>\nendobj\n",
        b"4 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 6 0 R /Resources << /Font << /F1 7 0 R >> >> >>\nendobj\n",
        f"5 0 obj\n<< /Length {len(stream1)} >>\nstream\n".encode("ascii") + stream1 + b"\nendstream\nendobj\n",
        f"6 0 obj\n<< /Length {len(stream2)} >>\nstream\n".encode("ascii") + stream2 + b"\nendstream\nendobj\n",
        b"7 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(bytes(out))


if __name__ == "__main__":
    target = Path(__file__).resolve().parent.parent / "data" / "documents" / "security_and_escalation_handbook.pdf"
    generate_pdf(target)
    print(f"Generated sample PDF: {target} ({target.stat().st_size} bytes)")
